from dataclasses import dataclass

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.history_import import RecordedCheck, RecordedVehicle
from app.db.models import StubProgress

EXHAUSTED_MESSAGE = "Записанные проверки этого ТС закончились"


@dataclass(frozen=True)
class StubOutcome:
    """Что выдал пост: проверку или признак, что автоматическая выдача закончилась."""

    check: RecordedCheck | None

    @property
    def exhausted(self) -> bool:
        return self.check is None


def _last_check(vehicle: RecordedVehicle) -> RecordedCheck | None:
    if not vehicle.sessions:
        return None
    return max(vehicle.sessions, key=lambda recorded: recorded.checked_at)


def issue_last_check(session: Session, vehicle: RecordedVehicle) -> StubOutcome:
    """Автоматическая выдача: последняя проверка ТС, пока она не отмечена израсходованной.

    Ничего не меняет: расход отмечает `mark_used` по исходу вызова ML.
    """
    last = _last_check(vehicle)
    progress = session.get(StubProgress, vehicle.vehicle_id)
    if last is None or (progress is not None and progress.last_check_played):
        return StubOutcome(check=None)
    return StubOutcome(check=last)


def mark_used(session: Session, vehicle_id: str) -> None:
    """Отмечает последнюю проверку ТС израсходованной; повторный вызов безвреден."""
    progress = session.get(StubProgress, vehicle_id)
    if progress is None:
        progress = StubProgress(vehicle_id=vehicle_id)
        session.add(progress)
    progress.last_check_played = True
    session.commit()


def pick_check(vehicle: RecordedVehicle, ml_session_id: str) -> RecordedCheck:
    """Ручной выбор (демо-режим): любая записанная проверка ТС; прогресс не меняется."""
    for recorded in vehicle.sessions:
        if recorded.session_id == ml_session_id:
            return recorded
    raise LookupError(f"у ТС {vehicle.vehicle_id} нет проверки {ml_session_id}")


def reset_progress(session: Session, vehicle_id: str | None = None) -> None:
    """Сброс: по одному ТС или по всему парку. Сессии и проверки не трогает."""
    statement = update(StubProgress).values(last_check_played=False)
    if vehicle_id is not None:
        statement = statement.where(StubProgress.vehicle_id == vehicle_id)
    session.execute(statement)
    session.commit()
