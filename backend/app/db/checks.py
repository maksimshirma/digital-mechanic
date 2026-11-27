from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.models import Check, DiagnosticSession, Draft
from app.db.sessions import require_active
from app.rules.result import ScenarioResult

CHECK_FAILED = "check_failed"
# Сценарий S19: код неисправности не подходит к двигателю ТС, вывода нет
NO_CONCLUSION_SCENARIO = "S19"


class MLResponse(BaseModel):
    """Минимум контракта Mock ML; остальные поля хранятся как есть."""

    model_config = ConfigDict(extra="allow")

    vehicle_id: str
    session_id: str
    status: Literal["normal", "anomaly", "check_failed"]


class InvalidMLResponse(ValueError):
    """Ответ не по контракту ML или от другого ТС: проверкой не становится."""


def add_check(
    db: Session, session: DiagnosticSession, ml_response: dict, result: ScenarioResult | None
) -> Check:
    """Добавляет проверку в активную сессию; время — момент ответа ML (сейчас).

    `result` — итог движка сценариев; None — сценарий посчитает дозаполнение при старте.

    Валидная проверка удаляет черновик сессии в той же транзакции.

    Сбои ML (404, 422, таймаут, 5xx) — не ответ по контракту и проверкой не становятся:
    их фиксирует журнал, сессия остаётся как есть.
    """
    require_active(session)
    try:
        response = MLResponse.model_validate(ml_response)
    except ValidationError as error:
        raise InvalidMLResponse(f"ответ не по контракту ML: {error.error_count()} ошибок") from None
    if response.vehicle_id != session.vehicle_id:
        raise InvalidMLResponse(
            f"ответ по ТС {response.vehicle_id}, "
            f"а сессия {session.public_id} по {session.vehicle_id}"
        )
    check = Check(
        session_id=session.id,
        ml_session_id=response.session_id,
        ml_response=ml_response,
        scenario=result.scenario if result else None,
        scenario_result=result.to_dict() if result else None,
        checked_at=utcnow(),
    )
    db.add(check)
    if is_ticketable(check):
        # Заявка строится по последней проверке для заявки: черновик старой проверки не нужен
        db.execute(delete(Draft).where(Draft.session_id == session.id))
    db.commit()
    return check


def stored_result(check: Check) -> ScenarioResult | None:
    """Сохранённый итог движка сценариев; None — ещё не посчитан."""
    return ScenarioResult.from_dict(check.scenario_result) if check.scenario_result else None


def is_valid(check: Check) -> bool:
    """Валидна любая проверка, кроме `check_failed` и S19; S14 валидна, но не дефект.

    Вычисляется при чтении, отдельным флагом не хранится.
    """
    return (
        check.ml_response.get("status") != CHECK_FAILED and check.scenario != NO_CONCLUSION_SCENARIO
    )


def last_valid_check(db: Session, session: DiagnosticSession) -> Check | None:
    """Проверка, по которой строятся вердикт и заявка."""
    checks = db.scalars(
        select(Check)
        .where(Check.session_id == session.id)
        .order_by(Check.checked_at.desc(), Check.id.desc())
    )
    return next((check for check in checks if is_valid(check)), None)


def is_ticketable(check: Check) -> bool:
    """Проверка, по которой можно строить заявку: любая, кроме `check_failed`.

    В отличие от валидной включает S19: «данных недостаточно» тоже ведёт к дефектовке.
    """
    return check.ml_response.get("status") != CHECK_FAILED


def last_ticketable_check(db: Session, session: DiagnosticSession) -> Check | None:
    """Проверка, к которой привязаны черновик и заявка."""
    checks = db.scalars(
        select(Check)
        .where(Check.session_id == session.id)
        .order_by(Check.checked_at.desc(), Check.id.desc())
    )
    return next((check for check in checks if is_ticketable(check)), None)
