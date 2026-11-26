import json
from collections.abc import Callable

from app.agent.tools import Observation, ToolRegistry, dump

REPEAT_WARNING = (
    "Этот вызов уже был с теми же аргументами. Не повторять: использовать полученное "
    "или вызвать с другими аргументами."
)
BLOCKED = "тот же вызов уже выполнен дважды"
BLOCKED_HINT = "Не вызывать снова. Ответить по тому, что уже известно, или сменить аргументы."


def _key(name: str, raw_args: str | dict | None) -> tuple[str, str]:
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) and raw_args else raw_args
        return name, json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
    except ValueError:
        return name, str(raw_args)


class RepeatGuard:
    """Защита от зацикливания в рамках одного сообщения механика.

    «Тот же вызов» — имя инструмента и аргументы целиком. Второй выполняется, но с
    предупреждением в наблюдении; третий не выполняется.
    """

    def __init__(
        self, tools: ToolRegistry, on_repeat: Callable[[str, int], None] | None = None
    ) -> None:
        self._tools = tools
        # Вызывается на каждом повторе: имя инструмента и номер вызова (2 — предупреждён, 3 — отказ)
        self._on_repeat = on_repeat
        self._seen: dict[tuple[str, str], int] = {}

    def schemas(self) -> list[dict]:
        return self._tools.schemas()

    async def execute(self, name: str, raw_args: str | dict | None) -> Observation:
        key = _key(name, raw_args)
        count = self._seen.get(key, 0)
        if count and self._on_repeat:
            self._on_repeat(name, count + 1)
        if count >= 2:
            return Observation(dump({"error": BLOCKED, "hint": BLOCKED_HINT}), is_error=True)
        self._seen[key] = count + 1
        observation = await self._tools.execute(name, raw_args)
        if count == 0:
            return observation
        result = json.loads(observation.text)
        return Observation(
            dump({"warning": REPEAT_WARNING, "result": result}), observation.is_error
        )
