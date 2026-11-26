import asyncio
import logging
from dataclasses import replace

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, model_validator

from app.adapters.result import Ok
from app.agent.api import build_session_agent
from app.agent.context import load_facts
from app.agent.draft_request import ticket_block
from app.agent.stream import stream_events
from app.db.citations import record_citations
from app.db.models import DiagnosticSession, Draft, SessionStatus, Ticket
from app.db.search import parse_session_id
from app.db.tickets import confirm_draft, edit_draft, get_draft, reset_confirmations, save_ticket
from app.hooks.alerts import JournalAlerts
from app.hooks.send import verify_ticket
from app.journal.recorder import JournalRecorder
from app.journal.services import JournaledToir

logger = logging.getLogger(__name__)

# Тело `POST /tickets` ТОиР: ровно поля контракта; `spare_parts` пока пустой
BODY_FIELDS = (
    "vehicle_id",
    "session_id",
    "anomaly_type",
    "conclusion",
    "urgency",
    "operations",
    "references",
)

router = APIRouter()


class DraftEdit(BaseModel):
    """Правка механика: только urgency, работы и заключение; ссылки не редактируются."""

    model_config = ConfigDict(extra="forbid")

    urgency: str | None = None
    operations: list[str] | None = None
    conclusion: str | None = None

    @model_validator(mode="after")
    def _something_changes(self) -> "DraftEdit":
        if not self.model_fields_set:
            raise ValueError("нужно хотя бы одно поле: urgency, operations или conclusion")
        return self


def draft_json(draft: Draft) -> dict:
    return {
        "fields": draft.fields,
        "first_confirmed": draft.first_confirmed_at is not None,
        "second_confirmed": draft.second_confirmed_at is not None,
    }


def _session(db, session_id: str) -> DiagnosticSession:
    number = parse_session_id(session_id)
    session = db.get(DiagnosticSession, number) if number else None
    if session is None:
        raise HTTPException(404, "сессия не найдена")
    return session


def _active(session: DiagnosticSession) -> None:
    if session.status != SessionStatus.ACTIVE:
        raise HTTPException(409, "сессия завершена")


@router.get("/sessions/{session_id}/draft")
def read_draft(session_id: str, request: Request) -> dict:
    """Черновик; пока механик не нажал первую кнопку, он скрыт и отвечает 404."""
    with request.app.state.session_factory() as db:
        draft = get_draft(db, _session(db, session_id))
        if draft is None or draft.first_confirmed_at is None:
            raise HTTPException(404, "черновика нет или он ещё не показан")
        return draft_json(draft)


@router.post("/sessions/{session_id}/draft/confirm")
def confirm_first(session_id: str, request: Request) -> dict:
    """Первое подтверждение: показывает черновик. Повтор ничего не меняет; второе — при отправке."""
    with request.app.state.session_factory() as db:
        session = _session(db, session_id)
        _active(session)
        draft = get_draft(db, session)
        if draft is None:
            raise HTTPException(404, "в сессии нет черновика")
        if draft.first_confirmed_at is None:
            draft = confirm_draft(db, session)
        return draft_json(draft)


@router.patch("/sessions/{session_id}/draft")
def patch_draft(session_id: str, body: DraftEdit, request: Request) -> dict:
    """Правка показанного черновика; допустимость значений проверяет хук перед отправкой."""
    with request.app.state.session_factory() as db:
        session = _session(db, session_id)
        _active(session)
        draft = get_draft(db, session)
        if draft is None:
            raise HTTPException(404, "в сессии нет черновика")
        if draft.first_confirmed_at is None:
            raise HTTPException(409, "черновик ещё не показан: сначала первое подтверждение")
        changes = body.model_dump(include=body.model_fields_set)
        return draft_json(edit_draft(db, session, changes))


def _lock(state, session_number: int) -> asyncio.Lock:
    """Блокировка на сессию: одновременные отправки идут по очереди. Бэкенд — один процесс."""
    locks = state.__dict__.setdefault("ticket_locks", {})
    return locks.setdefault(session_number, asyncio.Lock())


def _created(texts: dict[str, str], ticket_id: str) -> dict:
    return {"ticket_id": ticket_id, "message": texts["ticket.created"].format(ticket_id=ticket_id)}


@router.post("/sessions/{session_id}/ticket")
async def send_ticket(session_id: str, request: Request):
    """Второе подтверждение и отправка заявки в ТОиР одним вызовом.

    201 — создана; 200 — уже была создана, тот же `ticket_id`; 422 — хук не пропустил;
    502 — сбой ТОиР (S43), черновик сохранён, повтор тем же вызовом.
    """
    state = request.app.state
    with state.session_factory() as db:
        number = _session(db, session_id).id
    async with _lock(state, number):
        return await _send(state, number)


async def _send(state, number: int):
    texts = state.texts
    journal = JournalRecorder(state.session_factory, number, state.journal_secrets, state.limits)
    with state.session_factory() as db:
        session = db.get(DiagnosticSession, number)
        existing = db.query(Ticket).filter(Ticket.session_id == number).one_or_none()
        if existing is not None:
            return JSONResponse(_created(texts, existing.ticket_id), status_code=200)
        _active(session)
        draft = get_draft(db, session)
        if draft is None:
            raise HTTPException(404, "в сессии нет черновика")
        if draft.first_confirmed_at is not None:
            draft = confirm_draft(db, session)
        card = state.adapters.registry.card(session.vehicle_id)
        violations = verify_ticket(
            db,
            session,
            draft,
            state.ticket_template,
            texts,
            card.engine_model if card else "",
            JournalAlerts(journal),
        )
        if violations:
            reasons = [{"code": v.code, "message": v.message} for v in violations]
            return JSONResponse({"reasons": reasons}, status_code=422)
        body = {name: draft.fields[name] for name in BODY_FIELDS}
        body["spare_parts"] = []

    result = await JournaledToir(state.adapters.toir, journal).create_ticket(body)
    if not isinstance(result, Ok):
        message = texts[f"ticket.toir_{result.reason}"]
        payload = {"scenario": str(result.scenario), "kind": result.reason, "message": message}
        return JSONResponse(payload, status_code=502)

    with state.session_factory() as db:
        session = db.get(DiagnosticSession, number)
        try:
            save_ticket(db, session, result.value, body)
        except Exception:
            logger.exception("ТОиР принял заявку %s, но сохранить её не удалось", result.value)
            raise
        record_citations(db, number, [reference["manual"] for reference in body["references"]])
    return JSONResponse(_created(texts, result.value), status_code=201)


@router.post("/sessions/{session_id}/draft/rebuild")
def rebuild_draft(session_id: str, request: Request):
    """Пересборка черновика обычным обращением к агенту; ответ — поток SSE.

    Подтверждения сбрасываются сразу: новый черновик механик подтверждает заново. Лимит шагов,
    учёт расходов и отсечка по подписке действуют как для любого обращения.
    """
    state = request.app.state
    with state.session_factory() as db:
        session = _session(db, session_id)
        _active(session)
        card = state.adapters.registry.card(session.vehicle_id)
        if card is None:
            raise HTTPException(404, "ТС сессии нет в реестре")
        facts = load_facts(db, session.id, card)
        if facts.scenario is None or facts.scenario.ticket == "none":
            raise HTTPException(409, "сценарий проверки не предполагает заявку")
        reset_confirmations(db, session)
        db_id = session.id
    agent = build_session_agent(state, db_id, card)

    async def run(emit):
        result = await agent.ask(state.texts["agent.rebuild_message"], [], emit=emit)
        with state.session_factory() as db:
            ready = get_draft(db, db.get(DiagnosticSession, db_id)) is not None
            facts = load_facts(db, db_id, card)
        block = ticket_block(facts.scenario, {"agent": {"checks": []}}, state.texts, ready)
        return replace(result, ticket=block)

    return StreamingResponse(
        stream_events(run, state.texts["agent.stream_interrupted"]),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
