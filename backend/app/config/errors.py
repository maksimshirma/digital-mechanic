import sys
from collections.abc import Iterable

from pydantic import ValidationError


class ConfigError(Exception):
    """Ошибки конфигурации, собранные со всех источников: по строке на ошибку."""

    def __init__(self, lines: list[str]) -> None:
        super().__init__("\n".join(lines))
        self.lines = lines


def _reason(error: dict) -> str:
    if error["type"] == "missing":
        return "не задано"
    message = error["msg"]
    # Сообщения своих валидаторов приходят с префиксом "Value error, "
    return message.removeprefix("Value error, ")


def format_validation_error(
    source: str, error: ValidationError, upper: bool = False
) -> Iterable[str]:
    for item in error.errors():
        field = ".".join(str(part) for part in item["loc"])
        yield f"{source}: {field.upper() if upper else field} — {_reason(item)}"


def exit_with(error: ConfigError) -> None:
    print("Конфигурация не прошла проверку:", file=sys.stderr)
    for line in error.lines:
        print(f"  {line}", file=sys.stderr)
    raise SystemExit(1)
