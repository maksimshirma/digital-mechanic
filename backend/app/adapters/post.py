from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.adapters.ports import MlAdapter, PostStation, VehicleRegistry
from app.adapters.result import FailureScenario, Ok, Result
from app.db.history_import import RecordedCheck, RecordedVehicle
from app.db.stub_progress import issue_last_check, mark_used, reset_progress


class DbPostStation:
    """Заглушка поста: выдаёт последнюю записанную проверку ТС, флаг расхода хранится в базе."""

    def __init__(self, factory: sessionmaker[Session], registry: VehicleRegistry) -> None:
        self._factory = factory
        self._registry = registry

    def _vehicle(self, vehicle_id: str) -> RecordedVehicle:
        return RecordedVehicle(vehicle_id=vehicle_id, sessions=self._registry.checks(vehicle_id))

    def issue(self, vehicle_id: str) -> RecordedCheck | None:
        with self._factory() as session:
            return issue_last_check(session, self._vehicle(vehicle_id)).check

    def mark_used(self, vehicle_id: str) -> None:
        with self._factory() as session:
            mark_used(session, vehicle_id)

    def has_checks(self, vehicle_id: str) -> bool:
        return self.issue(vehicle_id) is not None

    def reset(self, vehicle_id: str | None = None) -> None:
        with self._factory() as session:
            reset_progress(session, vehicle_id)


@dataclass(frozen=True)
class Diagnosis:
    check: RecordedCheck | None  # выданная проверка; None — записанные закончились
    result: Result[dict] | None  # ответ ML; None, если запрашивать было нечего

    @property
    def exhausted(self) -> bool:
        return self.check is None


async def run_diagnosis(post: PostStation, ml: MlAdapter, vehicle_id: str) -> Diagnosis:
    """Пост выдаёт проверку → ML отвечает → проверка отмечается израсходованной.

    Расход — после ответа 200 и после S41 (иначе S41 повторялся бы бесконечно);
    после S40 и S42 следующий запрос получит ту же проверку.
    """
    check = post.issue(vehicle_id)
    if check is None:
        return Diagnosis(check=None, result=None)
    result = await ml.diagnose(vehicle_id, check.session_id)
    if isinstance(result, Ok) or result.scenario is FailureScenario.BAD_RESPONSE:
        post.mark_used(vehicle_id)
    return Diagnosis(check=check, result=result)
