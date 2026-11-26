import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Check, DiagnosticSession, Draft, JournalStep, Ticket

_OWN_ID = re.compile(r"DS-?(\d+)")
_ML_ID = re.compile(r"S-?(\d+)")


@dataclass(frozen=True)
class SessionDetails:
    """Сессия со всем, что к ней относится. Журнал отдаётся отдельно: он большой."""

    session: DiagnosticSession
    checks: list[Check]
    draft: Draft | None
    ticket: Ticket | None


def _normalize(query: str) -> str:
    return re.sub(r"\s+", "", query).upper()


def parse_session_id(query: str) -> int | None:
    """`ds-1`, ` DS-000001 `, `DS000001` -> 1; не id сессии -> None."""
    match = _OWN_ID.fullmatch(_normalize(query))
    return int(match.group(1)) if match else None


def _details(db: Session, session: DiagnosticSession) -> SessionDetails:
    checks = db.scalars(
        select(Check).where(Check.session_id == session.id).order_by(Check.checked_at, Check.id)
    ).all()
    draft = db.scalar(select(Draft).where(Draft.session_id == session.id))
    ticket = db.scalar(select(Ticket).where(Ticket.session_id == session.id))
    return SessionDetails(session=session, checks=list(checks), draft=draft, ticket=ticket)


def find_sessions(db: Session, query: str) -> list[SessionDetails]:
    """Поиск по своему id (`DS-…`: одна сессия или пусто) или по `session_id` проверки (`S-…`).

    По `S-…` отдаются все сессии с такой проверкой, включая импортированные, новые сверху:
    один `session_id` бывает в нескольких сессиях (повтор после сброса, ручной выбор в демо).
    """
    own = parse_session_id(query)
    if own is not None:
        found = db.get(DiagnosticSession, own)
        return [_details(db, found)] if found else []
    match = _ML_ID.fullmatch(_normalize(query))
    if match is None:
        return []
    ml_session_id = f"S-{match.group(1)}"
    sessions = db.scalars(
        select(DiagnosticSession)
        .where(
            DiagnosticSession.id.in_(
                select(Check.session_id).where(Check.ml_session_id == ml_session_id)
            )
        )
        .order_by(DiagnosticSession.created_at.desc(), DiagnosticSession.id.desc())
    )
    return [_details(db, session) for session in sessions]


def get_journal(db: Session, session_id: int) -> list[JournalStep]:
    """Журнал сессии по её номеру, шаги по порядку."""
    return list(
        db.scalars(
            select(JournalStep)
            .where(JournalStep.session_id == session_id)
            .order_by(JournalStep.position)
        )
    )
