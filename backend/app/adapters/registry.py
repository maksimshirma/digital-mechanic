from app.adapters.vehicles import VehicleCard
from app.db.history_import import RecordedCheck, VehicleEntry


class JsonVehicleRegistry:
    """Реестр ТС в памяти: записи загружены из `vehicles.json` при старте."""

    def __init__(self, entries: list[VehicleEntry]) -> None:
        card_fields = set(VehicleCard.model_fields)
        self._cards = {
            e.vehicle_id: VehicleCard(**e.model_dump(include=card_fields)) for e in entries
        }
        self._checks = {e.vehicle_id: list(e.sessions) for e in entries}

    def vehicles(self) -> list[VehicleCard]:
        return list(self._cards.values())

    def card(self, vehicle_id: str) -> VehicleCard | None:
        return self._cards.get(vehicle_id)

    def checks(self, vehicle_id: str) -> list[RecordedCheck]:
        return list(self._checks.get(vehicle_id, []))
