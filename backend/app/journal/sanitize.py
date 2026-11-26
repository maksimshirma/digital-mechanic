import base64
import math
import re
from collections.abc import Iterable, Mapping
from typing import Any

from app.config.settings import Settings

SECRET_MASK = "***"

# Заголовки запросов и конфигурация в журнал не попадают, что бы ни лежало в записи
DROPPED_KEYS = frozenset({"headers", "config", "authorization"})

_DATA_URL = re.compile(r"data:(?P<type>[\w/+.-]+);base64,(?P<data>[A-Za-z0-9+/=]+)")


def secrets_from_settings(settings: Settings) -> list[str]:
    """Значения секретов окружения: ключ OpenRouter и оба кода доступа."""
    values = (
        settings.openrouter_api_key,
        settings.access_code,
        settings.chief_access_code,
    )
    return [value.get_secret_value() for value in values]


def sanitize_content(
    content: Any,
    secrets: Iterable[str],
    image_paths: Mapping[str, str] | None = None,
) -> Any:
    """Содержимое записи журнала без секретов, заголовков, конфигурации и base64-картинок.

    Секреты заменяются на `***` во всех строках, включая вложенные. Картинка — data URL —
    становится `[image: <тип>, <размер> КБ, <путь>]`. Путь берётся из `image_paths`
    (data URL → путь фото сессии); у фото без записи, например госномера, его нет.
    """
    # Длинные секреты первыми: короткий не должен разрезать длинный, в который он входит
    masked = sorted({secret for secret in secrets if secret}, key=len, reverse=True)
    return _clean(content, masked, image_paths or {})


def _clean(value: Any, secrets: list[str], image_paths: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return _clean_text(value, secrets, image_paths)
    if isinstance(value, Mapping):
        return {
            _clean_text(str(key), secrets, image_paths): _clean(item, secrets, image_paths)
            for key, item in value.items()
            if str(key).lower() not in DROPPED_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_clean(item, secrets, image_paths) for item in value]
    return value


def _clean_text(text: str, secrets: list[str], image_paths: Mapping[str, str]) -> str:
    def describe(match: re.Match[str]) -> str:
        size = math.ceil(len(base64.b64decode(match["data"], validate=False)) / 1024)
        parts = [match["type"], f"{size} КБ"]
        path = image_paths.get(match[0])
        if path:
            parts.append(path)
        return f"[image: {', '.join(parts)}]"

    text = _DATA_URL.sub(describe, text)
    for secret in secrets:
        text = text.replace(secret, SECRET_MASK)
    return text
