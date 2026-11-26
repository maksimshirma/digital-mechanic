from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LlmPrice(BaseModel):
    """Прайс модели, $ за 1M токенов."""

    model_config = ConfigDict(extra="forbid")

    input_per_1m: Decimal = Field(ge=0)
    output_per_1m: Decimal = Field(ge=0)
    # Часть входа, прочитанная из кэша
    cached_input_per_1m: Decimal = Field(ge=0)


class LimitsConfig(BaseModel):
    """config/limits.yaml: период лимита подписки, цена вызова ML, прайс LLM."""

    model_config = ConfigDict(extra="forbid")

    period: Literal["day", "month"]
    timezone: str
    ml_call_price: Decimal = Field(ge=0)
    # Доля лимита, с которой показывается предупреждение
    warning_share: Decimal = Field(gt=0, le=1)
    llm_price: LlmPrice
    # Для строки хостинга в README: месячная цена машины, $, и ожидаемое число диагностик в месяц
    monthly_machine_usd: Decimal = Field(default=Decimal(20), gt=0)
    expected_diagnostics_per_month: int = Field(default=1000, gt=0)
    # Бюджет одного обращения к агенту, $: превышение пишет тревогу в журнал, цикл не прерывается
    step_budget_usd: Decimal = Field(default=Decimal("0.05"), gt=0)

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("неизвестный часовой пояс") from None
        return value
