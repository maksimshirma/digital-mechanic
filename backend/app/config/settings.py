from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    Field,
    HttpUrl,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config.errors import ConfigError, format_validation_error
from app.config.paths import PROJECT_ROOT, from_root

SQLITE_PREFIX = "sqlite:///"


def _existing_file(path: Path) -> Path:
    path = from_root(path)
    if not path.is_file():
        raise ValueError(f"файл не найден: {path}")
    return path


def _existing_dir(path: Path) -> Path:
    path = from_root(path)
    if not path.is_dir():
        raise ValueError(f"папка не найдена: {path}")
    return path


ExistingFile = Annotated[Path, AfterValidator(_existing_file)]
ExistingDir = Annotated[Path, AfterValidator(_existing_dir)]
NonEmpty = Annotated[str, Field(min_length=1)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mock_dir: ExistingDir
    mock_ml_url: HttpUrl
    mock_toir_url: HttpUrl
    vehicles_path: ExistingFile
    manuals_source_dir: ExistingDir
    # Пустой ключ допустим: бэкенд стартует, вызов LLM падает понятной ошибкой
    openrouter_api_key: SecretStr = SecretStr("")
    llm_model: NonEmpty
    llm_fallback_model: NonEmpty
    llm_timeout: float = Field(default=60.0, gt=0)
    # Судья оценки качества RAG: модель сильнее агентской. Бэкенду не нужна, только прогону набора
    judge_model: str | None = None
    database_url: NonEmpty
    access_code: SecretStr = Field(min_length=1)
    chief_access_code: SecretStr = Field(min_length=1)
    subscription_limit_usd: Decimal = Field(gt=0)
    demo_mode: bool
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    @field_validator("log_level", "log_format", mode="before")
    @classmethod
    def _normalize_case(cls, value: object, info) -> object:
        if not isinstance(value, str):
            return value
        return value.upper() if info.field_name == "log_level" else value.lower()

    @field_validator("chief_access_code")
    @classmethod
    def _codes_differ(cls, value: SecretStr, info: ValidationInfo) -> SecretStr:
        access = info.data.get("access_code")
        if access is not None and value.get_secret_value() == access.get_secret_value():
            raise ValueError("должен отличаться от ACCESS_CODE")
        return value

    @field_validator("database_url")
    @classmethod
    def _sqlite_path_from_root(cls, value: str) -> str:
        if value.startswith(SQLITE_PREFIX):
            path = Path(value.removeprefix(SQLITE_PREFIX))
            return SQLITE_PREFIX + str(from_root(path))
        return value


def load_settings(**overrides) -> Settings:
    try:
        return Settings(**overrides)
    except ValidationError as error:
        raise ConfigError(list(format_validation_error(".env", error, upper=True))) from None
