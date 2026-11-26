from app.adapters.ports import MlAdapter, ToirAdapter
from app.adapters.result import Result
from app.journal.recorder import Journal
from app.journal.records import KIND_SERVICE, service_content


class JournaledMl:
    """Адаптер ML, который пишет каждый вызов в журнал сессии."""

    def __init__(self, ml: MlAdapter, journal: Journal) -> None:
        self._ml = ml
        self._journal = journal

    async def diagnose(self, vehicle_id: str, session_id: str) -> Result[dict]:
        result = await self._ml.diagnose(vehicle_id, session_id)
        arguments = {"vehicle_id": vehicle_id, "session_id": session_id}
        self._journal.record(
            KIND_SERVICE,
            service_content("ml", "diagnose", arguments, result),
            self._journal.ml_price(result),
        )
        return result


class JournaledToir:
    """Адаптер ТОиР, который пишет каждый вызов в журнал сессии."""

    def __init__(self, toir: ToirAdapter, journal: Journal) -> None:
        self._toir = toir
        self._journal = journal

    async def create_ticket(self, body: dict) -> Result[str]:
        result = await self._toir.create_ticket(body)
        self._journal.record(
            KIND_SERVICE, service_content("toir", "create_ticket", {"body": body}, result)
        )
        return result
