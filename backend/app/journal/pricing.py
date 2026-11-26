from decimal import Decimal

from app.config.limits import LimitsConfig
from app.llm.types import Usage
from app.spend.ledger import llm_cost

__all__ = ["cached_share", "llm_cost", "ml_call_cost"]


def ml_call_cost(limits: LimitsConfig) -> Decimal:
    """Цена одного вызова ML: условная, из `limits.yaml`."""
    return limits.ml_call_price


def cached_share(usage: Usage) -> float:
    """Доля входа шага, прочитанная из кэша; пустой вход даёт 0."""
    return usage.cached_share
