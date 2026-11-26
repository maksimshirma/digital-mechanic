from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class FailureScenario(StrEnum):
    """Сбои внешних систем; что с ними делать дальше, решают правила сценариев."""

    NOT_FOUND = "S40"  # ТС или проверка не найдены
    BAD_RESPONSE = "S41"  # ответ ML не по контракту
    ML_UNAVAILABLE = "S42"  # ML недоступен
    TOIR_FAILED = "S43"  # ТОиР недоступен или отклонил заявку


@dataclass(frozen=True)
class Ok[T]:
    value: T


@dataclass(frozen=True)
class Failure:
    scenario: FailureScenario
    reason: str
    details: dict[str, Any] = field(default_factory=dict)


type Result[T] = Ok[T] | Failure
