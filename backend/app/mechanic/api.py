from fastapi import APIRouter, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from app.adapters.demo import DemoModeDisabled
from app.adapters.vehicles import VehicleCard
from app.db.history import HistoryEntry, vehicle_history
from app.db.models import DiagnosticSession, Photo, PhotoKind, SessionStatus
from app.db.photos import UPLOADS_DIR, save_photo
from app.db.search import parse_session_id
from app.db.sessions import complete_session, create_session

router = APIRouter(tags=["mechanic"])


def vehicle_json(card: VehicleCard) -> dict:
    return {
        "vehicle_id": card.vehicle_id,
        "garage_no": card.garage_no,
        "make": card.make,
        "model": card.model,
        "engine_model": card.engine_model,
    }


def _card(state, vehicle_id: str) -> VehicleCard:
    card = state.adapters.registry.card(vehicle_id)
    if card is None:
        raise HTTPException(404, "ТС не найдено")
    return card


def active_session(db, session_id: str) -> DiagnosticSession:
    """Сессия для записи: неизвестная — 404, завершённая — 409."""
    number = parse_session_id(session_id)
    session = db.get(DiagnosticSession, number) if number else None
    if session is None:
        raise HTTPException(404, "сессия не найдена")
    if session.status != SessionStatus.ACTIVE:
        raise HTTPException(409, "сессия завершена")
    return session


@router.get("/vehicles")
def vehicles(request: Request) -> list[dict]:
    """Список ТС для выбора; `checks_left` — есть ли у заглушки поста записанная проверка."""
    adapters = request.app.state.adapters
    return [
        {**vehicle_json(card), "checks_left": adapters.post.has_checks(card.vehicle_id)}
        for card in adapters.registry.vehicles()
    ]


class SessionRequest(BaseModel):
    vehicle_id: str


@router.post("/sessions", status_code=201)
def start_session(body: SessionRequest, request: Request) -> dict:
    """Механик подтвердил ТС: новая сессия, прежняя `active` сессия ТС завершается."""
    state = request.app.state
    card = _card(state, body.vehicle_id)
    with state.session_factory() as db:
        session = create_session(db, card.vehicle_id)
        public_id = session.public_id
    return {
        "session_id": public_id,
        "vehicle": {
            **vehicle_json(card),
            "checks_left": state.adapters.post.has_checks(card.vehicle_id),
        },
    }


def _entry_json(entry: HistoryEntry) -> dict:
    check, ticket = entry.check, entry.ticket
    return {
        "kind": entry.kind,
        "at": entry.at.isoformat(),
        "session_id": entry.session.public_id,
        "scenario": check.scenario if check else None,
        "status": check.ml_response.get("status") if check else None,
        "ticket_id": ticket.ticket_id if ticket else None,
    }


@router.get("/vehicles/{vehicle_id}/history")
def history(vehicle_id: str, request: Request, limit: int = Query(5, ge=0, le=100)) -> list[dict]:
    """Последние проверки и заявки ТС для карточки, новые сверху."""
    state = request.app.state
    _card(state, vehicle_id)
    with state.session_factory() as db:
        return [_entry_json(entry) for entry in vehicle_history(db, vehicle_id, limit)]


@router.post("/sessions/{session_id}/complete", status_code=204)
def complete(session_id: str, request: Request) -> Response:
    """«Завершить» без заявки."""
    with request.app.state.session_factory() as db:
        complete_session(db, active_session(db, session_id))
    return Response(status_code=204)


def has_stand_photo(db, session: DiagnosticSession) -> bool:
    query = select(Photo.id).where(Photo.session_id == session.id, Photo.kind == PhotoKind.STAND)
    return db.scalars(query).first() is not None


@router.post("/sessions/{session_id}/stand-photo", status_code=201)
async def stand_photo(session_id: str, photo: UploadFile, request: Request) -> Response:
    """Фото стенда: без него кнопка агента не запускает анализ; пересъёмка добавляет новое."""
    if not (photo.content_type or "").startswith("image/"):
        raise HTTPException(422, "нужно изображение")
    content = await photo.read()
    state = request.app.state
    with state.session_factory() as db:
        session = active_session(db, session_id)
        uploads = getattr(state, "uploads_dir", UPLOADS_DIR)
        save_photo(db, session, PhotoKind.STAND, content, photo.filename or "stand.jpg", uploads)
    return Response(status_code=201)


class DemoSwitch(BaseModel):
    on: bool


def _demo_state(demo) -> dict:
    return {"available": demo.available, "on": demo.is_on()}


@router.get("/demo")
def demo_state(request: Request) -> dict:
    """Переключатель демо показывается только при `available` (`DEMO_MODE=true`)."""
    return _demo_state(request.app.state.demo)


@router.put("/demo")
def switch_demo(body: DemoSwitch, request: Request) -> dict:
    demo = request.app.state.demo
    try:
        demo.set_on(body.on)
    except DemoModeDisabled as error:
        raise HTTPException(409, str(error)) from None
    return _demo_state(demo)


@router.get("/vehicles/{vehicle_id}/demo-checks")
def demo_checks(vehicle_id: str, request: Request) -> list[dict]:
    """Записанные проверки ТС для ручного выбора, включая импортированные."""
    state = request.app.state
    _card(state, vehicle_id)
    try:
        options = state.demo.options(vehicle_id)
    except DemoModeDisabled as error:
        raise HTTPException(409, str(error)) from None
    return [{"session_id": option.session_id, "label": option.label} for option in options]


@router.post("/vehicles/{vehicle_id}/reset-progress", status_code=204)
def reset_progress(vehicle_id: str, request: Request) -> Response:
    """Сброс прогресса заглушки поста по ТС; сессии и история не удаляются. Только в демо."""
    state = request.app.state
    _card(state, vehicle_id)
    if not state.demo.is_on():
        raise HTTPException(409, "демо-режим выключен")
    state.adapters.post.reset(vehicle_id)
    return Response(status_code=204)
