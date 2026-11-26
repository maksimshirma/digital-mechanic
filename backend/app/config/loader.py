from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from app.config.errors import ConfigError
from app.config.paths import PROJECT_ROOT
from app.config.registry import SCHEMAS
from app.config.settings import Settings, load_settings
from app.config.yaml_files import load_yaml_files

CONFIG_DIR = PROJECT_ROOT / "config"

Schema = TypeVar("Schema", bound=BaseModel)


@dataclass(frozen=True)
class Config:
    settings: Settings
    files: dict[str, BaseModel]

    def file(self, name: str, schema: type[Schema]) -> Schema:
        value = self.files[name]
        assert isinstance(value, schema)
        return value


def load_config(
    config_dir: Path = CONFIG_DIR,
    schemas: dict[str, type[BaseModel]] = SCHEMAS,
    **settings_overrides,
) -> Config:
    """Загружает .env и config/ один раз; ошибки обоих источников — одним списком."""
    errors: list[str] = []
    settings = None
    try:
        settings = load_settings(**settings_overrides)
    except ConfigError as error:
        errors.extend(error.lines)
    files, file_errors = load_yaml_files(config_dir, schemas)
    errors.extend(file_errors)
    if errors or settings is None:
        raise ConfigError(errors)
    return Config(settings=settings, files=files)
