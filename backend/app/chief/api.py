from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select

from app.access.guard import require_chief
from app.agent.kind import verdict_kind
from app.agent.verdict import status_color
from app.db.checks import is_valid, stored_result
from app.db.history import vehicle_history
from app.db.models import Check, DiagnosticSession, SpendRecord, Ticket, format_session_id
from app.db.search import parse_session_id
from app.mechanic.api import entry_json, vehicle_json
from app.rules.fleet_groups import fleet_groups, vehicle_group

router = APIRouter(prefix="/chief", tags=["chief"], dependencies=[Depends(require_chief)])

HISTORY_LIMIT = 20
SCORES_LIMIT = 5
TICKET_STATUS = "sent"  # заявка сохраняется только после приёма ТОиР


def _card(state, vehicle_id: str):
    card = state.adapters.registry.card(vehicle_id)
    if card is None:
        raise HTTPException(404, "ТС не найдено")
    return card


@router.get("/fleet")
def fleet(request: Request) -> list[dict]:
    """ТС реестра с группой в порядке приоритетного списка."""
    state = request.app.state
    cards = {card.vehicle_id: card for card in state.adapters.registry.vehicles()}
    with state.session_factory() as db:
        groups = fleet_groups(db, list(cards.values()), state.fleet_groups)
    return [
        {
            **vehicle_json(cards[item.vehicle_id]),
            "group": item.group.value,
            "urgency": item.urgency,
            "last_checked_at": item.last_checked_at.isoformat() if item.last_checked_at else None,
            "defects": item.defects,
            "notify_chief": item.notify_chief,
        }
        for item in groups
    ]


@router.get("/vehicles/{vehicle_id}")
def vehicle(vehicle_id: str, request: Request) -> dict:
    """Карточка ТС: группа, история и ряд `anomaly_score` последних валидных проверок."""
    state = request.app.state
    card = _card(state, vehicle_id)
    with state.session_factory() as db:
        checks = list(
            db.scalars(
                select(Check)
                .join(DiagnosticSession, Check.session_id == DiagnosticSession.id)
                .where(DiagnosticSession.vehicle_id == vehicle_id)
                .order_by(Check.checked_at.desc(), Check.id.desc())
            )
        )
        group = vehicle_group(vehicle_id, checks, state.fleet_groups)
        valid = [check for check in checks if is_valid(check)][:SCORES_LIMIT]
        scores = [
            {
                "session_id": format_session_id(check.session_id),
                "checked_at": check.checked_at.isoformat(),
                "anomaly_score": check.ml_response.get("anomaly_score"),
            }
            for check in reversed(valid)
        ]
        history = [entry_json(e) for e in vehicle_history(db, vehicle_id, HISTORY_LIMIT)]
    return {
        "vehicle": vehicle_json(card),
        "group": group.group.value,
        "history": history,
        "scores": scores,
    }


@router.get("/sessions/{session_id}")
def session_summary(session_id: str, request: Request) -> dict:
    """Сводка сессии: вердикт кода, заявка и стоимость; шаги — в журнале сессии."""
    number = parse_session_id(session_id)
    with request.app.state.session_factory() as db:
        session = db.get(DiagnosticSession, number) if number else None
        if session is None:
            raise HTTPException(404, "сессия не найдена")
        check = db.scalars(
            select(Check)
            .where(Check.session_id == session.id)
            .order_by(Check.checked_at.desc(), Check.id.desc())
        ).first()
        result = stored_result(check) if check else None
        ticket = db.scalar(select(Ticket).where(Ticket.session_id == session.id))
        cost = db.scalar(
            select(func.coalesce(func.sum(SpendRecord.cost_usd), 0)).where(
                SpendRecord.session_id == session.id
            )
        )
        verdict = None
        if check is not None:
            urgency = result.urgency if result else None
            kind = verdict_kind(result.scenario if result else "", check.ml_response.get("status"))
            verdict = {
                "status": status_color(kind, urgency),
                "action": result.action if result else None,
            }
        return {
            "session_id": session.public_id,
            "vehicle_id": session.vehicle_id,
            "urgency": result.urgency if result else None,
            "verdict": verdict,
            "ticket": {"ticket_id": ticket.ticket_id, "status": TICKET_STATUS} if ticket else None,
            "cost_usd": float(Decimal(cost)),
        }
