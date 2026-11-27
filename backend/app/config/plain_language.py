from pydantic import BaseModel, ConfigDict, Field


class PlainLanguageConfig(BaseModel):
    """config/plain-language.yaml: термины для промпта и пределы длины текстов вердикта."""

    model_config = ConfigDict(extra="forbid")

    # Пунктов в одном поле вердикта
    max_items: int = Field(ge=1)
    # Символов в одном пункте
    max_item_length: int = Field(ge=1)
    # Термин -> простое слово или пояснение
    terms: dict[str, str]

    def prompt_text(self) -> str:
        """Термины для промпта: «термин — пояснение» через точку с запятой."""
        return "; ".join(f"{term} — {plain}" for term, plain in self.terms.items())
