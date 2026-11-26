from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

AnomalyCode = Annotated[str, StringConstraints(pattern=r"^F(0[1-9]|1[0-4])$")]
ScenarioId = Annotated[str, StringConstraints(pattern=r"^S\d{2}$")]
Ratio = Annotated[float, Field(ge=0, le=1)]

Ticket = Literal["none", "offer", "offer_with_warning", "by_result"]
Urgency = Literal["low", "medium", "high", "by_score", "by_result", "bump", "none"]


class Levels(BaseModel):
    """Нижние границы ступеней: не ниже high — высокая, не ниже medium — средняя."""

    model_config = ConfigDict(extra="forbid")

    high: Ratio
    medium: Ratio


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confidence: Levels
    score: Levels


class ScenarioParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(min_length=1)
    ticket: Ticket
    urgency: Urgency
    notify_chief: bool


class ScenariosConfig(BaseModel):
    """config/scenarios.yaml: пороги, коды и параметры сценариев."""

    model_config = ConfigDict(extra="forbid")

    thresholds: Thresholds
    critical_codes: list[AnomalyCode]
    fuel_codes: dict[AnomalyCode, list[str]]
    precedence: list[ScenarioId]
    scenarios: dict[ScenarioId, ScenarioParams]
