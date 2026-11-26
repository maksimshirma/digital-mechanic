import logging
from datetime import UTC, datetime

import httpx

from app.adapters.result import Attempt, Failure, FailureScenario, Ok, Result
from app.config.external_services import ServiceTimeouts

logger = logging.getLogger(__name__)

UNAVAILABLE = "unavailable"  # таймаут, 5xx, отказ в соединении
REJECTED = "rejected"  # ТОиР ответил, но заявку не принял
BODY_EXCERPT = 500


class HttpToirAdapter:
    """Mock ТОиР или рабочая система по тому же контракту: `POST /tickets`.

    Одна попытка, без автоповтора: ТОиР не защищён от дублей, заявку повторяет только кнопка.
    Из настроек берётся только таймаут.
    """

    def __init__(self, client: httpx.AsyncClient, timeouts: ServiceTimeouts) -> None:
        self._client = client
        self._timeouts = timeouts

    async def aclose(self) -> None:
        await self._client.aclose()

    async def create_ticket(self, body: dict) -> Result[str]:
        try:
            response = await self._client.post(
                "/tickets", json=body, timeout=self._timeouts.timeout_s
            )
        except httpx.TimeoutException:
            return self._unavailable("таймаут")
        except httpx.TransportError:
            return self._unavailable("отказ в соединении")

        attempts = (Attempt(datetime.now(UTC), str(response.status_code)),)
        if response.status_code >= 500:
            return Failure(FailureScenario.TOIR_FAILED, UNAVAILABLE, _details(response), attempts)
        if response.status_code == 201:
            ticket_id = _ticket_id(response)
            if ticket_id:
                return Ok(ticket_id, attempts)
        return self._rejected(response, body, attempts)

    def _unavailable(self, outcome: str) -> Failure:
        attempts = (Attempt(datetime.now(UTC), outcome),)
        return Failure(FailureScenario.TOIR_FAILED, UNAVAILABLE, {"outcome": outcome}, attempts)

    def _rejected(
        self, response: httpx.Response, body: dict, attempts: tuple[Attempt, ...]
    ) -> Failure:
        details = _details(response)
        # Ошибка нашей стороны: заявка собрана неверно или ответ не по контракту
        logger.error(
            "ТОиР не принял заявку: код %s, ответ %s, vehicle_id=%s, session_id=%s",
            details["status_code"],
            details["body"],
            body.get("vehicle_id"),
            body.get("session_id"),
        )
        return Failure(FailureScenario.TOIR_FAILED, REJECTED, details, attempts)


def _ticket_id(response: httpx.Response) -> str | None:
    try:
        data = response.json()
    except ValueError:
        return None
    ticket_id = data.get("ticket_id") if isinstance(data, dict) else None
    return ticket_id if isinstance(ticket_id, str) and ticket_id else None


def _details(response: httpx.Response) -> dict:
    return {"status_code": response.status_code, "body": response.text[:BODY_EXCERPT]}
