from pydantic import BaseModel, ConfigDict, field_validator


class UnitsConfig(BaseModel):
    """config/units.yaml: единицы измерения и их написания для сверки чисел в ответах."""

    model_config = ConfigDict(extra="forbid")

    units: dict[str, list[str]]

    @field_validator("units")
    @classmethod
    def _spellings_are_unambiguous(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        if not value:
            raise ValueError("нужна хотя бы одна единица")
        seen: dict[str, str] = {}
        for unit, spellings in value.items():
            for spelling in (unit, *spellings):
                if not spelling.strip():
                    raise ValueError(f"пустое написание у единицы «{unit}»")
                key = spelling.casefold()
                if seen.setdefault(key, unit) != unit:
                    raise ValueError(f"«{spelling}» записано у единиц «{seen[key]}» и «{unit}»")
        return value
