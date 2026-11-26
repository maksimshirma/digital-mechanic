import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx

from app.adapters.ml_contract import contract_violations
from app.adapters.result import Attempt, Failure, FailureScenario, Ok, Result
from app.config.external_services import ServiceTimeouts

BODY_EXCERPT = 500


class HttpMlAdapter:
    """Mock ML или рабочий сервис по тому же контракту: `POST /diagnose`.

    Таймаут, 5xx и сбой соединения повторяются по `ServiceTimeouts`, пауза удваивается
    (`retry_delay_s × 2^(n−1)`). Остальные сбои не повторяются: повтор их не исправит.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        timeouts: ServiceTimeouts,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._client = client
        self._timeouts = timeouts
        self._sleep = sleep

    async def aclose(self) -> None:
        await self._client.aclose()

    async def diagnose(self, vehicle_id: str, session_id: str) -> Result[dict]:
        attempts: list[Attempt] = []
        last_outcome = ""
        for number in range(self._timeouts.retries + 1):
            if number:
                await self._sleep(self._timeouts.retry_delay_s * 2 ** (number - 1))
            try:
                response = await self._client.post(
                    "/diagnose",
                    json={"vehicle_id": vehicle_id, "session_id": session_id},
                    timeout=self._timeouts.timeout_s,
                )
            except httpx.TimeoutException:
                last_outcome = "таймаут"
            except httpx.TransportError:
                last_outcome = "отказ в соединении"
            else:
                last_outcome = str(response.status_code)
                if response.status_code < 500:
                    attempts.append(Attempt(datetime.now(UTC), last_outcome))
                    return _classify(response, vehicle_id, session_id, tuple(attempts))
            attempts.append(Attempt(datetime.now(UTC), last_outcome))
        return Failure(
            FailureScenario.ML_UNAVAILABLE,
            "ML недоступен",
            {"last_outcome": last_outcome},
            tuple(attempts),
        )


def _classify(
    response: httpx.Response, vehicle_id: str, session_id: str, attempts: tuple[Attempt, ...]
) -> Result[dict]:
    status = response.status_code
    if status == 404:
        return Failure(
            FailureScenario.NOT_FOUND, "ТС или проверка не найдены", _details(response), attempts
        )
    if status == 200:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            if violations := contract_violations(body, vehicle_id, session_id):
                return Failure(
                    FailureScenario.BAD_RESPONSE,
                    "ответ ML не по контракту",
                    {**_details(response), "violations": violations},
                    attempts,
                )
            return Ok(body, attempts)
        return Failure(
            FailureScenario.BAD_RESPONSE,
            "ответ ML не JSON-объект",
            _details(response),
            attempts,
        )
    # 400, 422 и любой другой код вне контракта: ошибка нашей стороны или сервиса, повтор не поможет
    return Failure(
        FailureScenario.BAD_RESPONSE, f"ML ответил {status}", _details(response), attempts
    )


def _details(response: httpx.Response) -> dict:
    return {"status_code": response.status_code, "body": response.text[:BODY_EXCERPT]}
