from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Поля черновика, которые шаблон упорядочивает; vehicle — vehicle_id, session_id, anomaly_type
TEMPLATE_FIELDS = ("vehicle", "conclusion", "urgency", "operations", "spare_parts", "references")

# Технические поля, которые идут вслед за полем шаблона
FIELD_KEYS: dict[str, tuple[str, ...]] = {
    "vehicle": ("vehicle_id", "session_id", "anomaly_type"),
    "conclusion": ("conclusion",),
    "urgency": ("urgency",),
    "operations": ("operations",),
    "spare_parts": ("spare_parts",),
    "references": ("references",),
}


class ConclusionRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_length: int = Field(ge=1)
    rules: list[str] = Field(min_length=1)


class OperationsRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_items: int = Field(ge=1)
    max_items: int = Field(ge=1)
    max_length: int = Field(ge=1)
    rules: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _min_not_above_max(self) -> "OperationsRules":
        if self.min_items > self.max_items:
            raise ValueError("min_items не должен быть больше max_items")
        return self


class TicketTemplate(BaseModel):
    """config/ticket-template.yaml: порядок полей, длины и правила формулировок черновика."""

    model_config = ConfigDict(extra="forbid")

    fields: list[str]
    conclusion: ConclusionRules
    operations: OperationsRules

    @field_validator("fields")
    @classmethod
    def _fields_are_a_permutation(cls, value: list[str]) -> list[str]:
        if sorted(value) != sorted(TEMPLATE_FIELDS):
            raise ValueError(f"должен содержать ровно: {', '.join(TEMPLATE_FIELDS)}")
        return value

    def ordered(self, values: dict) -> dict:
        """Поля черновика в порядке шаблона."""
        return {key: values[key] for name in self.fields for key in FIELD_KEYS[name]}
