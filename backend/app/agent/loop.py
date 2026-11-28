import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from app.agent.guard import RepeatGuard
from app.agent.tools import Observation, ToolRegistry
from app.journal.alerts import AlertType, record_alert
from app.journal.recorder import Journal
from app.journal.records import (
    KIND_STEP,
    OUTCOME_ANSWER,
    OUTCOME_ERROR,
    OUTCOME_LIMIT,
    OUTCOME_TOOL_CALLS,
    step_content,
)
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
    # Блок «заявка» ответа на пересборку черновика; для вердикта он внутри `verdict`
    ticket: dict | None = None
    # Рисунки руководств для ответа в чате: id, подпись, документ, страница
    figures: list[dict] = field(default_factory=list)


class AgentLoop:
    """Модель → вызовы инструментов → наблюдения → снова модель, пока она не ответит текстом.

    Шаг — одно обращение к модели. На последнем шаге инструменты не выдаются, и ответ всегда
    текстом. Один цикл обслуживает и кнопку «Получить результат», и вопрос в чате.
    """

    def __init__(
        self,
        llm: Llm,
        tools: ToolRegistry,
        max_steps: int,
        step_limit_text: str,
        journal: Journal | None = None,
    ) -> None:
        self._llm = llm
        self._journal = journal
        self._tools = tools
        self._max_steps = max_steps
        self._step_limit_text = step_limit_text

    async def run(self, messages: list[Message], emit: Emit = silent_emit) -> AgentResult:
        conversation = list(messages)
        guard = RepeatGuard(self._tools, self._on_repeat)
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
            try:
                reply = await self._llm.complete(request, None if last else self._tools.schemas())
            except Exception as error:
                self._record(None, None, [], OUTCOME_ERROR, error=str(error))
                raise
            usages.append(reply.usage)
            calls = [] if last else reply.message.get("tool_calls") or []
            if not calls:
                text = (reply.message.get("content") or "").strip()
                self._record(reply, text, [], OUTCOME_LIMIT if last else OUTCOME_ANSWER)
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
            # Запись шага ставится до вызовов: вызов внешнего сервиса попадёт в журнал после неё
            thought = reply.message.get("content")
            position = self._record(reply, thought, calls, OUTCOME_TOOL_CALLS)
            executed: list[dict] = []
            for call in calls:
                observation = await self._execute(guard, call, emit)
                executed.append(_executed(call, observation))
                message = {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": observation.text,
                }
                conversation.append(message)
                added.append(message)
            self._record(reply, thought, executed, OUTCOME_TOOL_CALLS, position=position)
        raise AssertionError("недостижимо: последний шаг всегда возвращает ответ")

    def _on_repeat(self, name: str, number: int) -> None:
        if self._journal is None:
            return
        outcome = "не выполнен" if number > 2 else "выполнен с предупреждением"
        text = f"Повтор вызова {name}: {number}-й раз с теми же аргументами, {outcome}"
        record_alert(self._journal, AlertType.REPEAT, text)

    def _record(
        self,
        reply: LlmReply | None,
        thought: str | None,
        calls: list[dict],
        outcome: str,
        error: str | None = None,
        position: int | None = None,
    ) -> int | None:
        """Пишет шаг в журнал; с `position` — заменяет уже записанный шаг."""
        if self._journal is None:
            return None
        content = step_content(
            model=reply.model if reply else None,
            usage=reply.usage if reply else None,
            thought=thought,
            calls=[_executed(call, None) if "function" in call else call for call in calls],
            outcome=outcome,
            error=error,
        )
        if position is not None:
            self._journal.update(position, KIND_STEP, content)
            return position
        price = self._journal.llm_price(reply.usage) if reply else Decimal(0)
        return self._journal.record(KIND_STEP, content, price)

    async def _execute(self, guard: RepeatGuard, call: dict, emit: Emit) -> Observation:
        function = call.get("function", {})
        name = function.get("name", "")
        await emit("status", {"tool": name})
        observation = await guard.execute(name, function.get("arguments"))
        logger.info("инструмент %s: %s", name, "ошибка" if observation.is_error else "ок")
        return observation


def _executed(call: dict, observation: Observation | None) -> dict:
    """Вызов в виде записи журнала; без наблюдения, пока инструмент не выполнен."""
    function = call.get("function", {})
    return {
        "name": function.get("name", ""),
        "arguments": function.get("arguments"),
        "observation": observation.text if observation else None,
    }
