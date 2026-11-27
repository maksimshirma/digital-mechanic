from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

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


async def choose_vehicle_stream(texts: dict[str, str]) -> AsyncIterator[str]:
    """Чат без ТС: просьба выбрать ТС тем же потоком SSE, без обращения к агенту."""
    yield sse(TEXT, {"text": texts["agent.choose_vehicle"]})
    yield sse(DONE, {"steps": 0, "limit_reached": False})


def build_session_agent(state, session_db_id: int, card):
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
    )
    return build_agent(
        llm=MeteredLlm(state.llm, state.ledger, session_id=session_db_id),
        tool_context=context,
        texts=state.texts,
        config=state.agent_config,
        journal=journal,
        units=getattr(state, "unit_table", None),
        alerts=JournalAlerts(journal),
    )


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
    if limit_exceeded(state.ledger):
        return StreamingResponse(
            limit_stream(state.texts), media_type="text/event-stream", headers=sse_headers
        )
    agent = build_session_agent(state, db_id, card)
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


def _vehicle(card) -> dict:
    return {
        "vehicle_id": card.vehicle_id,
        "garage_no": card.garage_no,
        "make": card.make,
        "model": card.model,
        "engine_model": card.engine_model,
    }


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
            "vehicles": [_vehicle(card) for card in cards],
        }
    try:
        result = await recognize_plate(
            MeteredLlm(state.llm, state.ledger, SpendKind.PLATE), state.texts, body.image, cards
        )
    except (LlmUnavailable, LlmError) as error:
        message = getattr(error, "message", state.texts["llm.unavailable"])
        raise HTTPException(503, message) from None
    if result.status == "candidate":
        return {"status": "candidate", "plate": result.plate, "vehicle": _vehicle(result.card)}
    return {
        "status": "choose_from_list",
        "reason": result.status,
        "plate": result.plate,
        "vehicles": [_vehicle(card) for card in cards],
    }
