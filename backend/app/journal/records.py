import enum
import json
from typing import Any

from app.adapters.result import Failure, Ok, Result
from app.llm.types import Usage

KIND_STEP = "step"
KIND_SERVICE = "service"
KIND_ALERT = "alert"


class AlertType(enum.StrEnum):
    REPEAT = "repeat"
    HOOK_DENIED = "hook_denied"
    BUDGET = "budget"


def alert_content(alert_type: AlertType, text: str, step: int | None) -> dict:
    """Тревога: тип, текст и номер шага журнала, к которому она относится."""
    return {"type": str(alert_type), "text": text, "step": step}


# Исход шага: ответ, лимит шагов, ошибка; `tool_calls` — модель вызвала инструменты,
# цикл идёт дальше
OUTCOME_ANSWER = "answer"
OUTCOME_LIMIT = "limit"
OUTCOME_ERROR = "error"
OUTCOME_TOOL_CALLS = "tool_calls"


def _arguments(raw: Any) -> Any:
    if isinstance(raw, str) and raw:
        try:
            return json.loads(raw)
        except ValueError:
            return raw
    return raw or {}


def _price() -> dict:
    # Значения считает расчёт стоимости; пока он не подключён, поля пустые
    return {"step": None, "request_total": None, "session_total": None}


def step_content(
    *,
    model: str | None,
    usage: Usage | None,
    thought: str | None,
    calls: list[dict],
    outcome: str,
    error: str | None = None,
) -> dict:
    """Шаг агента: одно обращение к модели и вызовы инструментов, которые она запросила.

    `calls` — элементы `{"name", "arguments", "observation"}`; наблюдение целиком, текстом.
    """
    usage = usage or Usage()
    content: dict[str, Any] = {
        "model": model,
        "tokens": {
            "input": usage.prompt_tokens,
            "output": usage.completion_tokens,
            "cached": usage.cached_tokens,
        },
        "thought": thought,
        "calls": [{**call, "arguments": _arguments(call.get("arguments"))} for call in calls],
        "price": _price(),
        "outcome": outcome,
    }
    if error:
        content["error"] = error
    return content


def service_content(service: str, name: str, arguments: dict, result: Result) -> dict:
    """Вызов внешнего сервиса: что отправили, что вернулось, сколько попыток."""
    attempts = [
        {"at": attempt.at.isoformat(), "outcome": attempt.outcome} for attempt in result.attempts
    ]
    if isinstance(result, Failure):
        observation: Any = {
            "scenario": str(result.scenario),
            "reason": result.reason,
            "details": result.details,
        }
    else:
        assert isinstance(result, Ok)
        observation = result.value
    return {
        "service": service,
        "call": {"name": name, "arguments": arguments},
        "observation": observation,
        "attempts": attempts,
        "price": _price(),
        "outcome": "error" if isinstance(result, Failure) else "ok",
    }
