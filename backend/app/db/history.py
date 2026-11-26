from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Check, DiagnosticSession, Ticket


@dataclass(frozen=True)
class HistoryEntry:
    """Запись истории ТС: проверка или заявка со своей сессией."""

    kind: Literal["check", "ticket"]
    at: datetime
    session: DiagnosticSession
    check: Check | None = None
    ticket: Ticket | None = None


def vehicle_history(db: Session, vehicle_id: str, limit: int | None = None) -> list[HistoryEntry]:
    """Проверки (включая `check_failed`) и заявки ТС, новые сверху.

    В историю входят и импортированные из `vehicles.json`, и наши. `limit` — сколько
    последних записей отдать; без него отдаются все.
    """
    if limit is not None and limit < 0:
        raise ValueError("limit не может быть отрицательным")
    checks = select(Check, DiagnosticSession).join(
        DiagnosticSession, Check.session_id == DiagnosticSession.id
    )
    tickets = select(Ticket, DiagnosticSession).join(
        DiagnosticSession, Ticket.session_id == DiagnosticSession.id
    )
    checks = checks.where(DiagnosticSession.vehicle_id == vehicle_id).order_by(
        Check.checked_at.desc(), Check.id.desc()
    )
    tickets = tickets.where(DiagnosticSession.vehicle_id == vehicle_id).order_by(
        Ticket.created_at.desc(), Ticket.id.desc()
    )
    if limit is not None:
        # Первые `limit` объединения лежат среди первых `limit` каждого списка
        checks, tickets = checks.limit(limit), tickets.limit(limit)
    entries = [
        HistoryEntry("check", check.checked_at, session, check=check)
        for check, session in db.execute(checks)
    ] + [
        HistoryEntry("ticket", ticket.created_at, session, ticket=ticket)
        for ticket, session in db.execute(tickets)
    ]
    # Заявка создаётся после проверки, по которой построена: при равном времени она выше
    entries.sort(key=lambda entry: (entry.at, entry.kind == "ticket"), reverse=True)
    return entries[:limit]
