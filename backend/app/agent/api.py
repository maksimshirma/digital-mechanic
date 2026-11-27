from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.adapters.demo import DemoModeDisabled
from app.agent.assembly import build_agent
from app.agent.images import InvalidImage, validate_images
from app.agent.plate_recognition import recognize_plate
from app.agent.search import UnavailableSearch
from app.agent.stream import DONE, TEXT, sse, stream_events
from app.agent.tools import ToolContext
from app.db.models import DiagnosticSession, SessionStatus, SpendKind
from app.db.search import parse_session_id
from app.hooks.alerts import JournalAlerts
from app.journal.recorder import JournalRecorder
from app.journal.services import JournaledMl, JournaledToir
from app.llm.client import LlmUnavailable
from app.llm.types import LlmError
from app.mechanic.api import has_stand_photo, vehicle_json
from app.spend.cutoff import LIMIT_REASON, limit_exceeded, limit_stream
from app.spend.metered import MeteredLlm, MeteredMl

router = APIRouter()


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AgentRequest(BaseModel):
    kind: Literal["button", "chat"]
    text: str = Field(default="", description="Вопрос механика; для кнопки не нужен")
    history: list[HistoryMessage] = []
    images: list[str] = Field(default=[], description="Фото вопроса: data URL, JPEG или PNG")
    demo_check: str | None = Field(
        default=None, description="Демо-режим: `session_id` выбранной записанной проверки ТС"
    )


async def choose_vehicle_stream(texts: dict[str, str]) -> AsyncIterator[str]:
    """Чат без ТС: просьба выбрать ТС тем же потоком SSE, без обращения к агенту."""
    yield sse(TEXT, {"text": texts["agent.choose_vehicle"]})
    yield sse(DONE, {"steps": 0, "limit_reached": False})


def build_session_agent(state, session_db_id: int, card, manual_check=None):
    """Агент одной сессии: журнал, адаптеры с записью вызовов и всё, что нужно инструментам."""
    journal = JournalRecorder(
        state.session_factory, session_db_id, state.journal_secrets, state.limits
    )
    adapters = replace(
        state.adapters,
        ml=JournaledMl(MeteredMl(state.adapters.ml, state.ledger, session_db_id), journal),
        toir=JournaledToir(state.adapters.toir, journal),
    )
    context = ToolContext(
        session_factory=state.session_factory,
        session_id=session_db_id,
        card=card,
        adapters=adapters,
        engine=state.scenario_engine,
        search=getattr(state, "manual_search", UnavailableSearch()),
        texts=state.texts,
        ticket_template=state.ticket_template,
        manual_check=manual_check,
    )
    return build_agent(
        llm=MeteredLlm(state.llm, state.ledger, session_id=session_db_id),
        tool_context=context,
        texts=state.texts,
        config=state.agent_config,
        journal=journal,
        units=getattr(state, "unit_table", None),
        plain=getattr(state, "plain_language", None),
        alerts=JournalAlerts(journal),
    )


def _manual_check(state, body: AgentRequest, vehicle_id: str):
    """Выбранная в демо проверка: демо выключено — 409, у ТС такой проверки нет — 422."""
    if body.demo_check is None:
        return None
    if body.kind != "button":
        raise HTTPException(422, "проверка выбирается только для кнопки")
    try:
        return state.demo.pick(vehicle_id, body.demo_check)
    except DemoModeDisabled as error:
        raise HTTPException(409, str(error)) from None
    except LookupError as error:
        raise HTTPException(422, str(error)) from None


@router.post("/sessions/{session_id}/agent/stream")
async def agent_stream(session_id: str, body: AgentRequest, request: Request):
    """Кнопка «Получить результат» и вопрос в чате; ответ — поток SSE."""
    state = request.app.state
    number = parse_session_id(session_id)
    with state.session_factory() as db:
        session = db.get(DiagnosticSession, number) if number else None
        if session is None:
            raise HTTPException(404, "сессия не найдена")
        if session.status != SessionStatus.ACTIVE:
            raise HTTPException(409, "сессия завершена")
        stand_photo = has_stand_photo(db, session)
        card = state.adapters.registry.card(session.vehicle_id)
        db_id = session.id
    sse_headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    if card is None:
        # Нет ТС — нет двигателя и руководства: ни цикл агента, ни LLM, ни поиск не вызываются
        return StreamingResponse(
            choose_vehicle_stream(state.texts), media_type="text/event-stream", headers=sse_headers
        )
    if body.kind == "chat" and not body.text.strip():
        raise HTTPException(422, "пустой вопрос")
    if body.kind == "button" and body.images:
        raise HTTPException(422, "к кнопке фото не прикладываются")
    try:
        images = validate_images(body.images)
    except InvalidImage as error:
        raise HTTPException(422, str(error)) from None
    if body.kind == "button" and not stand_photo:
        raise HTTPException(409, "нет фото стенда")
    manual_check = _manual_check(state, body, card.vehicle_id)
    if limit_exceeded(state.ledger):
        return StreamingResponse(
            limit_stream(state.texts), media_type="text/event-stream", headers=sse_headers
        )
    agent = build_session_agent(state, db_id, card, manual_check)
    history = [message.model_dump() for message in body.history]

    async def run(emit):
        if body.kind == "button":
            return await agent.get_result(history, emit=emit)
        return await agent.ask(body.text, history, images=images, emit=emit)

    return StreamingResponse(
        stream_events(run, state.texts["agent.stream_interrupted"]),
        media_type="text/event-stream",
        headers=sse_headers,
    )


class PlateRequest(BaseModel):
    image: str = Field(description="Фото номера: data URL, JPEG или PNG")


@router.post("/plate/recognize")
async def recognize(body: PlateRequest, request: Request) -> dict:
    """Госномер по фото. Сессию не создаёт: ТС подтверждает механик, при неудаче — список."""
    state = request.app.state
    try:
        validate_images([body.image])
    except InvalidImage as error:
        raise HTTPException(422, str(error)) from None
    cards = state.adapters.registry.vehicles()
    if limit_exceeded(state.ledger):
        return {
            "status": "choose_from_list",
            "reason": LIMIT_REASON,
            "plate": None,
            "vehicles": [vehicle_json(card) for card in cards],
        }
    try:
        result = await recognize_plate(
            MeteredLlm(state.llm, state.ledger, SpendKind.PLATE), state.texts, body.image, cards
        )
    except (LlmUnavailable, LlmError) as error:
        message = getattr(error, "message", state.texts["llm.unavailable"])
        raise HTTPException(503, message) from None
    if result.status == "candidate":
        return {"status": "candidate", "plate": result.plate, "vehicle": vehicle_json(result.card)}
    return {
        "status": "choose_from_list",
        "reason": result.status,
        "plate": result.plate,
        "vehicles": [vehicle_json(card) for card in cards],
    }
