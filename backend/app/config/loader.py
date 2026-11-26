from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from app.config.errors import ConfigError
from app.config.paths import PROJECT_ROOT
from app.config.registry import CROSS_CHECKS, SCHEMAS, CrossCheck
from app.config.settings import Settings, load_settings
from app.config.texts import LOCALES_PATH, load_texts
from app.config.yaml_files import load_yaml_files

CONFIG_DIR = PROJECT_ROOT / "config"

Schema = TypeVar("Schema", bound=BaseModel)


@dataclass(frozen=True)
class Config:
    settings: Settings
    files: dict[str, BaseModel]
    # Словарь текстов бэкенда: `scenario.S00.action` -> текст
    texts: dict[str, str]

    def file(self, name: str, schema: type[Schema]) -> Schema:
        value = self.files[name]
        assert isinstance(value, schema)
        return value


def load_config(
    config_dir: Path = CONFIG_DIR,
    schemas: dict[str, type[BaseModel]] = SCHEMAS,
    locales_path: Path = LOCALES_PATH,
    cross_checks: list[CrossCheck] = CROSS_CHECKS,
    **settings_overrides,
) -> Config:
    """Загружает .env, config/ и словарь текстов один раз; все ошибки — одним списком."""
    errors: list[str] = []
    settings = None
    try:
        settings = load_settings(**settings_overrides)
    except ConfigError as error:
        errors.extend(error.lines)
    files, file_errors = load_yaml_files(config_dir, schemas)
    errors.extend(file_errors)
    texts, text_errors = load_texts(locales_path)
    errors.extend(text_errors)
    if not file_errors and not text_errors:
        for check in cross_checks:
            errors.extend(check(files, texts))
    if errors or settings is None:
        raise ConfigError(errors)
    return Config(settings=settings, files=files, texts=texts)
