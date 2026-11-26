from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class FailureScenario(StrEnum):
    """Сбои внешних систем и лимит подписки; что делать дальше, решают правила сценариев."""

    NOT_FOUND = "S40"  # ТС или проверка не найдены
    BAD_RESPONSE = "S41"  # ответ ML не по контракту
    ML_UNAVAILABLE = "S42"  # ML недоступен
    TOIR_FAILED = "S43"  # ТОиР недоступен или отклонил заявку
    LIMIT_EXCEEDED = "S44"  # лимит подписки исчерпан: ML и LLM не вызываются


@dataclass(frozen=True)
class Attempt:
    """Одна попытка вызова: когда и чем кончилась (код ответа, «таймаут», «отказ в соединении»)."""

    at: datetime
    outcome: str


@dataclass(frozen=True)
class Ok[T]:
    value: T
    attempts: tuple[Attempt, ...] = ()


@dataclass(frozen=True)
class Failure:
    scenario: FailureScenario
    reason: str
    details: dict[str, Any] = field(default_factory=dict)
    attempts: tuple[Attempt, ...] = ()


type Result[T] = Ok[T] | Failure
