from pydantic import BaseModel, ConfigDict, Field


class ManualEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str = Field(min_length=1)
    title: str = Field(min_length=1)
    engine_models: list[str] = Field(min_length=1)


class ManualsConfig(BaseModel):
    """config/manuals.yaml: стартовые руководства."""

    model_config = ConfigDict(extra="forbid")

    manuals: list[ManualEntry]


class RagConfig(BaseModel):
    """config/rag.yaml: настройки поиска по руководствам."""

    model_config = ConfigDict(extra="forbid")

    embedding_model: str = Field(min_length=1)
    # Порог на косинус вектора: ниже — «нет данных». Подбирается замером на тестовом наборе
    similarity_threshold: float = Field(default=0.8, ge=0, le=1)
    top_k: int = Field(default=5, ge=1)
    # Квота на документ в выдаче без выбранного документа
    max_per_document: int = Field(default=3, ge=1)
    # Порог близости рисунков; пусто — общий similarity_threshold
    figure_threshold: float | None = Field(default=None, ge=0, le=1)
    # Кросс-энкодер для re-ranking кандидатов; пусто — выключен. Включается по замеру
    reranker_model: str = ""


def check_manual_models(manuals: ManualsConfig, fleet_models: set[str]) -> list[str]:
    """Строки ошибок «файл: поле — причина» для моделей вне реестра ТС."""
    return [
        f"config/manuals.yaml: manuals.{index}.engine_models — «{model}» нет в реестре ТС"
        for index, manual in enumerate(manuals.manuals)
        for model in manual.engine_models
        if model not in fleet_models
    ]
