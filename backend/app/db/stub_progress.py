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


def play_last_check(session: Session, vehicle: RecordedVehicle) -> StubOutcome:
    """Автоматическая выдача: последняя проверка ТС один раз, дальше — «закончились»."""
    progress = session.get(StubProgress, vehicle.vehicle_id)
    if progress is None:
        progress = StubProgress(vehicle_id=vehicle.vehicle_id)
        session.add(progress)
    last = _last_check(vehicle)
    if last is None or progress.last_check_played:
        session.commit()
        return StubOutcome(check=None)
    progress.last_check_played = True
    session.commit()
    return StubOutcome(check=last)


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
