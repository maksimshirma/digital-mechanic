from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.adapters.ports import MlAdapter, VehicleRegistry
from app.adapters.post import Diagnosis
from app.db.history_import import RecordedCheck, RecordedVehicle
from app.db.models import AppFlag
from app.db.stub_progress import pick_check

DEMO_FLAG = "demo_mode"
STATUS_LABELS = {"normal": "норма", "check_failed": "сбой записи"}


class DemoModeDisabled(Exception):
    """Демо-режим выключен или недоступен: API отвечает отказом."""


@dataclass(frozen=True)
class DemoOption:
    session_id: str
    label: str


def check_label(check: RecordedCheck) -> str:
    """Подпись проверки в списке: «S-0005 — F08, отклонение», «S-0001 — норма»."""
    if check.status == "anomaly":
        code = (check.model_extra or {}).get("anomaly_type")
        return (
            f"{check.session_id} — {code}, отклонение"
            if code
            else f"{check.session_id} — отклонение"
        )
    return f"{check.session_id} — {STATUS_LABELS.get(check.status, check.status)}"


class DemoMode:
    """Ручной выбор записанной проверки ТС для демо.

    Переключатель один на приложение, хранится в базе, по умолчанию выключен. При
    `DEMO_MODE=false` он недоступен и ручной выбор отказан, даже если в базе стоит «включено».
    """

    def __init__(
        self, factory: sessionmaker[Session], enabled_in_env: bool, registry: VehicleRegistry
    ) -> None:
        self._factory = factory
        self._enabled_in_env = enabled_in_env
        self._registry = registry

    @property
    def available(self) -> bool:
        """Показывать ли переключатель: определяется `DEMO_MODE`."""
        return self._enabled_in_env

    def is_on(self) -> bool:
        if not self._enabled_in_env:
            return False
        with self._factory() as session:
            flag = session.get(AppFlag, DEMO_FLAG)
            return flag is not None and flag.value

    def set_on(self, on: bool) -> None:
        if not self._enabled_in_env:
            raise DemoModeDisabled("демо-режим недоступен: DEMO_MODE=false")
        with self._factory() as session:
            flag = session.get(AppFlag, DEMO_FLAG)
            if flag is None:
                session.add(AppFlag(key=DEMO_FLAG, value=on))
            else:
                flag.value = on
            session.commit()

    def _require_on(self) -> None:
        if not self.is_on():
            raise DemoModeDisabled("демо-режим выключен")

    def options(self, vehicle_id: str) -> list[DemoOption]:
        """Все записанные проверки ТС, включая импортированные, по `checked_at`."""
        self._require_on()
        return [DemoOption(c.session_id, check_label(c)) for c in self._registry.checks(vehicle_id)]

    def pick(self, vehicle_id: str, ml_session_id: str) -> RecordedCheck:
        """Ручной выбор; прогресс поста не меняется."""
        self._require_on()
        vehicle = RecordedVehicle(vehicle_id=vehicle_id, sessions=self._registry.checks(vehicle_id))
        return pick_check(vehicle, ml_session_id)


async def run_manual_diagnosis(
    demo: DemoMode, ml: MlAdapter, vehicle_id: str, ml_session_id: str
) -> Diagnosis:
    """Выбранная вручную проверка уходит в ML; флаг расхода не ставится ни при каком исходе."""
    check = demo.pick(vehicle_id, ml_session_id)
    return Diagnosis(check=check, result=await ml.diagnose(vehicle_id, check.session_id))
