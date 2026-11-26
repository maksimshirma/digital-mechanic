from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from app.adapters.result import Result
from app.db.history_import import RecordedCheck


class VehicleCard(BaseModel):
    model_config = ConfigDict(extra="ignore")

    vehicle_id: str
    garage_no: str
    make: str
    model: str | None
    vehicle_type: str
    engine_model: str
    fuel: str


@runtime_checkable
class MlAdapter(Protocol):
    async def diagnose(self, vehicle_id: str, session_id: str) -> Result[dict]:
        """POST /diagnose: ответ ML по контракту или сбой S40–S42."""
        ...


@runtime_checkable
class ToirAdapter(Protocol):
    async def create_ticket(self, body: dict) -> Result[str]:
        """POST /tickets: `ticket_id` или сбой S43."""
        ...


@runtime_checkable
class VehicleRegistry(Protocol):
    def vehicles(self) -> list[VehicleCard]: ...

    def card(self, vehicle_id: str) -> VehicleCard | None: ...

    def checks(self, vehicle_id: str) -> list[RecordedCheck]:
        """Записанные проверки ТС по `checked_at`."""
        ...


@runtime_checkable
class PostStation(Protocol):
    def issue(self, vehicle_id: str) -> RecordedCheck | None:
        """Следующая проверка для записи или None, если записанные закончились."""
        ...

    def mark_used(self, vehicle_id: str) -> None: ...

    def has_checks(self, vehicle_id: str) -> bool: ...

    def reset(self, vehicle_id: str | None = None) -> None:
        """Сброс одного ТС или (None) всего парка."""
        ...


@runtime_checkable
class PartsSupplier(Protocol):
    async def find(self, anomaly_type: str, engine_model: str) -> list[str]: ...
