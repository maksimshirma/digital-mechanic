from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.checks import last_ticketable_check
from app.db.models import DiagnosticSession, Draft, EndReason, Ticket
from app.db.sessions import complete_session, require_active


class NoValidCheckError(Exception):
    """Черновик и заявка строятся по последней валидной проверке, а её в сессии нет."""

    def __init__(self, session: DiagnosticSession) -> None:
        super().__init__(f"в сессии {session.public_id} нет валидной проверки")
        self.session = session


class DraftMissingError(Exception):
    """Подтверждать нечего: черновика в сессии нет."""


def get_draft(db: Session, session: DiagnosticSession) -> Draft | None:
    return db.scalar(select(Draft).where(Draft.session_id == session.id))


def save_draft(db: Session, session: DiagnosticSession, fields: dict) -> Draft:
    """Один черновик на сессию, привязан к последней валидной проверке.

    Обновление (пересборка моделью) заменяет поля целиком и сбрасывает оба подтверждения.
    """
    require_active(session)
    check = last_ticketable_check(db, session)
    if check is None:
        raise NoValidCheckError(session)
    draft = get_draft(db, session)
    if draft is None:
        draft = Draft(session_id=session.id, check_id=check.id, fields=fields)
        db.add(draft)
    else:
        draft.check_id = check.id
        draft.fields = fields
        draft.first_confirmed_at = None
        draft.second_confirmed_at = None
    db.commit()
    return draft


def confirm_draft(db: Session, session: DiagnosticSession) -> Draft:
    """Первое подтверждение, затем второе; когда подтверждены оба, ничего не меняет."""
    require_active(session)
    draft = get_draft(db, session)
    if draft is None:
        raise DraftMissingError(f"в сессии {session.public_id} нет черновика")
    if draft.first_confirmed_at is None:
        draft.first_confirmed_at = utcnow()
    elif draft.second_confirmed_at is None:
        draft.second_confirmed_at = utcnow()
    db.commit()
    return draft


def reset_confirmations(db: Session, session: DiagnosticSession) -> Draft | None:
    """Сбрасывает оба подтверждения, поля черновика остаются; нет черновика — None."""
    require_active(session)
    draft = get_draft(db, session)
    if draft is not None:
        draft.first_confirmed_at = None
        draft.second_confirmed_at = None
        db.commit()
    return draft


# Поля, которые механик правит в черновике; остальное — от кода и модели
EDITABLE_FIELDS = ("urgency", "operations", "conclusion")


def edit_draft(db: Session, session: DiagnosticSession, changes: dict) -> Draft:
    """Правка механика: urgency, работы, заключение. Подтверждения не сбрасываются.

    Допустимость значений проверяет хук перед отправкой. Любое другое поле — ошибка:
    ссылки механик не редактирует.
    """
    require_active(session)
    draft = get_draft(db, session)
    if draft is None:
        raise DraftMissingError(f"в сессии {session.public_id} нет черновика")
    unknown = sorted(set(changes) - set(EDITABLE_FIELDS))
    if unknown:
        raise ValueError(f"поля нельзя править: {', '.join(unknown)}")
    draft.fields = {**draft.fields, **changes}
    db.commit()
    return draft


def save_ticket(db: Session, session: DiagnosticSession, ticket_id: str, body: dict) -> Ticket:
    """Сохраняет принятую ТОиР заявку и закрывает сессию с причиной `ticket`.

    Вызывается только после успешной отправки. Сбой ТОиР сюда не доходит: заявки нет,
    черновик и подтверждения остаются, отправку можно повторить. Вторая заявка в сессии
    отклоняется, потому что сессия уже завершена.
    """
    require_active(session)
    check = last_ticketable_check(db, session)
    if check is None:
        raise NoValidCheckError(session)
    anomaly_type = body.get("anomaly_type")
    if not anomaly_type:
        raise ValueError("в теле заявки нет anomaly_type")
    ticket = Ticket(
        ticket_id=ticket_id,
        session_id=session.id,
        check_id=check.id,
        anomaly_type=anomaly_type,
        body=body,
    )
    db.add(ticket)
    try:
        complete_session(db, session, EndReason.TICKET)
    except Exception:
        db.rollback()
        raise
    return ticket
