from pydantic import BaseModel, ConfigDict, Field


class ServiceTimeouts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timeout_s: float = Field(gt=0)
    retries: int = Field(ge=0)
    retry_delay_s: float = Field(ge=0)


class ExternalServices(BaseModel):
    """config/external-services.yaml: таймауты и повторы вызовов внешних сервисов."""

    model_config = ConfigDict(extra="forbid")

    ml: ServiceTimeouts
    toir: ServiceTimeouts
