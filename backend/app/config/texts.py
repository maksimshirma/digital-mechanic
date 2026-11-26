import json
from pathlib import Path

from app.config.paths import PROJECT_ROOT

LOCALES_PATH = PROJECT_ROOT / "backend" / "app" / "locales" / "ru.json"


def _flatten(prefix: str, node: object, into: dict[str, str], errors: list[str], source: str):
    if isinstance(node, str):
        into[prefix] = node
    elif isinstance(node, dict):
        for key, value in node.items():
            _flatten(f"{prefix}.{key}" if prefix else key, value, into, errors, source)
    else:
        errors.append(f"{source}: {prefix} — ожидается строка или объект")


def load_texts(path: Path = LOCALES_PATH) -> tuple[dict[str, str], list[str]]:
    """Словарь текстов бэкенда: вложенные ключи склеены точкой (`scenario.S00.action`)."""
    source = (
        path.relative_to(PROJECT_ROOT).as_posix()
        if path.is_relative_to(PROJECT_ROOT)
        else path.name
    )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, [f"{source} — файл не найден"]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return {}, [f"{source}: не удалось прочитать — {error}"]
    texts: dict[str, str] = {}
    errors: list[str] = []
    _flatten("", raw, texts, errors, source)
    return texts, errors
