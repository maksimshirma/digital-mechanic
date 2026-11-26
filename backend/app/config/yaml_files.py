from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from app.config.errors import format_validation_error


def load_yaml_files(
    config_dir: Path, schemas: dict[str, type[BaseModel]]
) -> tuple[dict[str, BaseModel], list[str]]:
    """Читает и проверяет все зарегистрированные файлы; ошибки копит, а не бросает."""
    loaded: dict[str, BaseModel] = {}
    errors: list[str] = []
    for name, schema in schemas.items():
        source = f"config/{name}"
        path = config_dir / name
        if not path.is_file():
            errors.append(f"{source} — файл не найден")
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            where = f"строка {mark.line + 1}" if mark else "разбор"
            errors.append(f"{source}: {where} — неверный YAML")
            continue
        try:
            loaded[name] = schema.model_validate(data if data is not None else {})
        except ValidationError as error:
            errors.extend(format_validation_error(source, error))
    return loaded, errors
