from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.bootstrap import DEFAULT_SUBSCRIBER_ID
from app.db.models import DiagnosticSession, EndReason, SessionSource, SessionStatus


class SessionClosedError(Exception):
    """Запись или завершение в уже завершённой сессии."""

    def __init__(self, session: DiagnosticSession) -> None:
        super().__init__(f"сессия {session.public_id} завершена")
        self.session = session


def require_active(session: DiagnosticSession) -> None:
    """Проверка перед любой записью в сессию (проверка, черновик, фото, заявка)."""
    if session.status is not SessionStatus.ACTIVE:
        raise SessionClosedError(session)


def _close(session: DiagnosticSession, reason: EndReason) -> None:
    session.status = SessionStatus.COMPLETED
    session.end_reason = reason
    session.completed_at = utcnow()


def create_session(
    db: Session, vehicle_id: str, subscriber_id: str = DEFAULT_SUBSCRIBER_ID
) -> DiagnosticSession:
    """Новая сессия ТС. Прежняя active сессия этого ТС завершается с причиной `superseded`."""
    previous = db.scalars(
        select(DiagnosticSession).where(
            DiagnosticSession.vehicle_id == vehicle_id,
            DiagnosticSession.status == SessionStatus.ACTIVE,
        )
    )
    for old in previous:
        _close(old, EndReason.SUPERSEDED)
    created = DiagnosticSession(
        vehicle_id=vehicle_id,
        subscriber_id=subscriber_id,
        status=SessionStatus.ACTIVE,
        source=SessionSource.LIVE,
    )
    db.add(created)
    db.commit()
    return created


def complete_session(
    db: Session, session: DiagnosticSession, reason: EndReason = EndReason.MANUAL
) -> DiagnosticSession:
    """Завершает активную сессию: «Завершить» (`manual`) или отправка заявки (`ticket`)."""
    require_active(session)
    _close(session, reason)
    db.commit()
    return session
