from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class Passage:
    """Фрагмент руководства: документ, страница PDF, текст."""

    document: str
    page: int
    text: str


@dataclass(frozen=True)
class FigureRef:
    """Рисунок руководства с подписью: id для ссылки `/api/figures/{id}`, документ, страница PDF."""

    id: str
    caption: str
    document: str
    page: int


@runtime_checkable
class ManualSearch(Protocol):
    """Поиск по руководствам двигателя ТС; реализация приходит из поиска по руководствам."""

    @property
    def available(self) -> bool: ...

    def search(
        self, engine_model: str, query: str, document: str | None = None
    ) -> list[Passage]: ...

    def documents(self, engine_model: str) -> list[str]:
        """Названия руководств двигателя, по которым идёт поиск."""
        ...

    def figures(
        self,
        engine_model: str,
        query: str,
        document: str | None = None,
        prefer_pages: Collection[tuple[str, int]] = (),
    ) -> list[FigureRef]:
        """Рисунки руководств двигателя по номеру или описанию; лучшие первыми.

        `prefer_pages` — (название документа, страница) из результатов поиска агента: при
        повторяющемся номере рисунка первыми идут рисунки с этих страниц.
        """
        ...


class UnavailableSearch:
    """Поиск не подключён: инструмент отвечает «поиск недоступен», S20 не считается."""

    available = False

    def search(self, engine_model: str, query: str, document: str | None = None) -> list[Passage]:
        return []

    def documents(self, engine_model: str) -> list[str]:
        return []

    def figures(
        self,
        engine_model: str,
        query: str,
        document: str | None = None,
        prefer_pages: Collection[tuple[str, int]] = (),
    ) -> list[FigureRef]:
        return []
