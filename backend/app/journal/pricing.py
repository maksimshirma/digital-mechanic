from decimal import Decimal

from app.config.limits import LimitsConfig
from app.llm.types import Usage

PER_MILLION = Decimal(1_000_000)


def llm_cost(usage: Usage, limits: LimitsConfig) -> Decimal:
    """Цена шага LLM: `usage.cost` OpenRouter, а без него — по прайсу из `limits.yaml`.

    Формула совпадает с `spend.ledger.llm_cost` из спеки `access-and-subscription`; после
    слияния той ветки этот дубль заменяется её функцией.
    """
    if usage.cost_usd is not None:
        return Decimal(str(usage.cost_usd))
    price = limits.llm_price
    fresh = max(usage.prompt_tokens - usage.cached_tokens, 0)
    return (
        fresh * price.input_per_1m
        + usage.cached_tokens * price.cached_input_per_1m
        + usage.completion_tokens * price.output_per_1m
    ) / PER_MILLION


def ml_call_cost(limits: LimitsConfig) -> Decimal:
    """Цена одного вызова ML: условная, из `limits.yaml`."""
    return limits.ml_call_price


def cached_share(usage: Usage) -> float:
    """Доля входа шага, прочитанная из кэша; пустой вход даёт 0."""
    return usage.cached_share
