import asyncio
import logging
from collections.abc import Awaitable, Callable

from app.llm.openrouter import OpenRouterClient
from app.llm.types import LlmError, LlmReply, Message

logger = logging.getLogger(__name__)

# Первая попытка и три повтора после пауз 1, 2, 4 с
RETRY_DELAYS_S = (1.0, 2.0, 4.0)


class LlmUnavailable(Exception):
    """Основная и запасная модель не ответили; `message` — текст механику из словаря."""

    def __init__(self, message: str, last_error: LlmError) -> None:
        super().__init__(message)
        self.message = message
        self.last_error = last_error


class LlmClient:
    """Запрос к LLM с повторами и запасной моделью.

    Повторяются только 429, 5xx, таймаут и обрыв. После трёх повторов запрос уходит в запасную
    модель, там те же правила. Остальные 4xx и ошибки формата поднимаются сразу: повтор и другая
    модель их не исправят.
    """

    def __init__(
        self,
        transport: OpenRouterClient,
        model: str,
        fallback_model: str,
        unavailable_text: str,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._transport = transport
        self._model = model
        self._fallback_model = fallback_model
        self._unavailable_text = unavailable_text
        self._sleep = sleep

    async def complete(self, messages: list[Message], tools: list[dict] | None = None) -> LlmReply:
        try:
            return await self._with_retries(self._model, messages, tools)
        except LlmError as error:
            if not error.retryable:
                raise
            logger.warning("основная модель недоступна (%s), запасная", error.outcome)
        try:
            return await self._with_retries(self._fallback_model, messages, tools)
        except LlmError as error:
            if not error.retryable:
                raise
            raise LlmUnavailable(self._unavailable_text, error) from error

    async def _with_retries(
        self, model: str, messages: list[Message], tools: list[dict] | None
    ) -> LlmReply:
        for delay in (None, *RETRY_DELAYS_S):
            if delay is not None:
                await self._sleep(delay)
            try:
                return await self._transport.complete(model, messages, tools)
            except LlmError as error:
                if not error.retryable or delay == RETRY_DELAYS_S[-1]:
                    raise
        raise AssertionError("недостижимо")
