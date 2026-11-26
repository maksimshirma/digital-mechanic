from dataclasses import dataclass
from typing import Any

type Message = dict[str, Any]


@dataclass(frozen=True)
class Usage:
    """Расход токенов одного запроса; `cached_tokens` — часть входа, прочитанная из кэша."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None

    @property
    def cached_share(self) -> float:
        return self.cached_tokens / self.prompt_tokens if self.prompt_tokens else 0.0


@dataclass(frozen=True)
class LlmReply:
    message: Message
    usage: Usage
    model: str


class LlmError(Exception):
    """Сбой запроса к LLM. `retryable` — повтор может помочь: 429, 5xx, таймаут, обрыв."""

    def __init__(self, outcome: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(outcome)
        self.outcome = outcome
        self.status = status
        self.retryable = retryable
