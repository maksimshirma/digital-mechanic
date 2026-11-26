import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

from app.agent.guard import RepeatGuard
from app.agent.tools import Observation, ToolRegistry
from app.llm.types import LlmReply, Message, Usage

logger = logging.getLogger(__name__)

LAST_STEP_NOTE = (
    "[система] Лимит шагов исчерпан, инструменты недоступны. Ответь по собранным данным "
    "и честно скажи, чего не хватило."
)


class Llm(Protocol):
    async def complete(self, messages: list[Message], tools: list[dict] | None) -> LlmReply: ...


type Emit = Callable[[str, dict], Awaitable[None]]


async def silent_emit(kind: str, data: dict) -> None:
    return None


@dataclass(frozen=True)
class AgentResult:
    text: str
    steps: int
    # Сообщения, добавленные циклом: ответы модели и наблюдения инструментов
    new_messages: list[Message] = field(default_factory=list)
    usages: list[Usage] = field(default_factory=list)
    limit_reached: bool = False
    # Весь разговор до ответа: запрос механика, история и новые сообщения цикла
    conversation: list[Message] = field(default_factory=list)
    # Вердикт кнопки «Получить результат»; для вопросов в чате пусто
    verdict: dict | None = None


class AgentLoop:
    """Модель → вызовы инструментов → наблюдения → снова модель, пока она не ответит текстом.

    Шаг — одно обращение к модели. На последнем шаге инструменты не выдаются, и ответ всегда
    текстом. Один цикл обслуживает и кнопку «Получить результат», и вопрос в чате.
    """

    def __init__(self, llm: Llm, tools: ToolRegistry, max_steps: int, step_limit_text: str) -> None:
        self._llm = llm
        self._tools = tools
        self._max_steps = max_steps
        self._step_limit_text = step_limit_text

    async def run(self, messages: list[Message], emit: Emit = silent_emit) -> AgentResult:
        conversation = list(messages)
        guard = RepeatGuard(self._tools)
        added: list[Message] = []
        usages: list[Usage] = []
        for step in range(1, self._max_steps + 1):
            last = step == self._max_steps
            await emit("status", {"step": step})
            request = (
                [*conversation, {"role": "user", "content": LAST_STEP_NOTE}]
                if last
                else conversation
            )
            reply = await self._llm.complete(request, None if last else self._tools.schemas())
            usages.append(reply.usage)
            calls = [] if last else reply.message.get("tool_calls") or []
            if not calls:
                text = (reply.message.get("content") or "").strip()
                added.append({"role": "assistant", "content": text})
                return AgentResult(
                    text=text or self._step_limit_text,
                    steps=step,
                    new_messages=added,
                    usages=usages,
                    limit_reached=last,
                    conversation=[*conversation, added[-1]],
                )
            conversation.append(reply.message)
            added.append(reply.message)
            for call in calls:
                observation = await self._execute(guard, call, emit)
                message = {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": observation.text,
                }
                conversation.append(message)
                added.append(message)
        raise AssertionError("недостижимо: последний шаг всегда возвращает ответ")

    async def _execute(self, guard: RepeatGuard, call: dict, emit: Emit) -> Observation:
        function = call.get("function", {})
        name = function.get("name", "")
        await emit("status", {"tool": name})
        observation = await guard.execute(name, function.get("arguments"))
        logger.info("инструмент %s: %s", name, "ошибка" if observation.is_error else "ок")
        return observation
