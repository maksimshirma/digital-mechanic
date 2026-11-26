"""Поддельный внешний сервис для тестов адаптеров: httpx.MockTransport, порт не нужен."""

from collections import deque

import httpx


def reply(status: int, body: dict | str | None = None) -> httpx.Response:
    if isinstance(body, dict):
        return httpx.Response(status, json=body)
    return httpx.Response(status, text=body or "")


def timeout() -> httpx.ReadTimeout:
    return httpx.ReadTimeout("таймаут")


def refused() -> httpx.ConnectError:
    return httpx.ConnectError("отказ в соединении")


class FakeService:
    """Отвечает по очереди: ответ (`reply`) или исключение (`timeout`, `refused`).

    Последний элемент очереди повторяется. Все запросы копятся в `requests`.
    """

    def __init__(self, *script: httpx.Response | Exception) -> None:
        self._script = deque(script or (reply(200, {}),))
        self.requests: list[httpx.Request] = []

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        step = self._script[0] if len(self._script) == 1 else self._script.popleft()
        if isinstance(step, Exception):
            raise step
        return step

    def client(self, base_url: str = "http://fake") -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._handle), base_url=base_url)
