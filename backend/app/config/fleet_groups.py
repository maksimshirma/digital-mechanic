from pydantic import BaseModel, ConfigDict, Field

from app.config.scenarios import ScenarioId


class FleetGroupsConfig(BaseModel):
    """config/fleet-groups.yaml: окно и пороги групп парка."""

    model_config = ConfigDict(extra="forbid")

    window: int = Field(ge=1)
    defect_checks: int = Field(ge=1)
    min_checks: int = Field(ge=0)
    critical_scenarios: list[ScenarioId]
