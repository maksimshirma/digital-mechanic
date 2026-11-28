import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.assembly import Adapters
from app.adapters.vehicles import VehicleCard
from app.agent.search import FigureRef, ManualSearch
from app.config.ticket_template import TicketTemplate
from app.db.history_import import RecordedCheck
from app.rules.engine import ScenarioEngine
from app.rules.result import ScenarioResult

logger = logging.getLogger(__name__)


class ToolError(Exception):
    """Ошибка инструмента: уходит модели текстом вместе с подсказкой, что делать."""

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


@dataclass(frozen=True)
class ToolContext:
    """Всё, что нужно инструментам: сессия, ТС, адаптеры, сценарии, поиск, тексты, шаблон заявки."""

    session_factory: sessionmaker[Session]
    session_id: int
    card: VehicleCard
    adapters: Adapters
    engine: ScenarioEngine
    search: ManualSearch
    texts: dict[str, str]
    ticket_template: TicketTemplate
    # Проверка, выбранная механиком в демо-режиме; без неё проверку выдаёт заглушка поста
    manual_check: RecordedCheck | None = None
    # Решения движка по вызовам run_diagnostics этого обращения: код сценария остаётся у кода,
    # модель его не видит, а вердикт берёт отсюда
    decisions: list[ScenarioResult] = field(default_factory=list)
    # Рисунки, которые show_figures нашёл в этом обращении: уходят механику под ответом
    figures: list[FigureRef] = field(default_factory=list)
    # Страницы (название документа, номер), которые search_manual вернул в этом обращении
    found_pages: set[tuple[str, int]] = field(default_factory=set)


@dataclass(frozen=True)
class Observation:
    text: str
    is_error: bool = False


Handler = Callable[[ToolContext, Any], Awaitable[dict]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    handler: Handler

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args.model_json_schema(),
            },
        }


def dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


class ToolRegistry:
    """Инструменты модели: схемы для запроса и выполнение вызова с ошибками текстом."""

    def __init__(self, tools: list[Tool], context: ToolContext) -> None:
        self._tools = {tool.name: tool for tool in tools}
        self._context = context

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def schemas(self) -> list[dict]:
        return [tool.schema() for tool in self._tools.values()]

    async def execute(self, name: str, raw_args: str | dict | None) -> Observation:
        tool = self._tools.get(name)
        if tool is None:
            return _error(
                f"нет инструмента «{name}»", f"Доступные инструменты: {', '.join(self.names)}."
            )
        try:
            args = tool.args.model_validate(_decode(raw_args))
        except (ValueError, ValidationError) as error:
            return _error(
                f"неверные аргументы: {_short(error)}",
                "Исправить аргументы по схеме инструмента и вызвать снова.",
            )
        try:
            return Observation(dump(await tool.handler(self._context, args)))
        except ToolError as error:
            return _error(error.message, error.hint)
        except Exception:
            logger.exception("инструмент %s упал", name)
            return _error(
                "внутренняя ошибка инструмента",
                "Не повторять тот же вызов; ответить механику по тому, что уже известно.",
            )


def _decode(raw: str | dict | None) -> dict:
    if raw is None or raw == "":
        return {}
    return raw if isinstance(raw, dict) else json.loads(raw)


def _short(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()
        ) or str(error)
    return str(error)


def _error(message: str, hint: str) -> Observation:
    return Observation(dump({"error": message, "hint": hint}), is_error=True)


def build_registry(context: ToolContext) -> ToolRegistry:
    from app.agent.diagnostics import DIAGNOSTICS
    from app.agent.draft import ticket_draft_tool
    from app.agent.manual_search import SHOW_FIGURES, search_manual_tool

    search = search_manual_tool(context.search.documents(context.card.engine_model))
    return ToolRegistry(
        [DIAGNOSTICS, search, SHOW_FIGURES, ticket_draft_tool(context.ticket_template)], context
    )
