from pydantic import BaseModel, ConfigDict, field_validator


class GlossaryConfig(BaseModel):
    """config/glossary.yaml: сокращения и единицы для поиска по словам.

    `terms`: сокращение -> полные названия; `units`: группы единиц, которые руководства
    используют вперемешку (кгс·м и Н·м); `ignore` — просмотренные, расширять нечего.
    """

    model_config = ConfigDict(extra="forbid")

    terms: dict[str, list[str]] = {}
    units: list[list[str]] = []
    # Сокращения и единицы, которые расширять не нужно: просмотрены и оставлены как есть
    ignore: list[str] = []

    @field_validator("terms")
    @classmethod
    def _forms_not_empty(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        for term, forms in value.items():
            if not term.strip() or not forms or any(not form.strip() for form in forms):
                raise ValueError(f"у сокращения «{term}» нужны непустые полные названия")
        return value

    @field_validator("units")
    @classmethod
    def _groups_have_two_units(cls, value: list[list[str]]) -> list[list[str]]:
        for group in value:
            if len(group) < 2 or any(not unit.strip() for unit in group):
                raise ValueError(f"в группе единиц {group} нужно минимум две непустые")
        return value
