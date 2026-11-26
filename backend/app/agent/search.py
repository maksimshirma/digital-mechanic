from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class Passage:
    """Фрагмент руководства: документ, страница PDF, текст."""

    document: str
    page: int
    text: str


@runtime_checkable
class ManualSearch(Protocol):
    """Поиск по руководствам двигателя ТС; реализация приходит из поиска по руководствам."""

    @property
    def available(self) -> bool: ...

    def search(self, engine_model: str, query: str) -> list[Passage]: ...


class UnavailableSearch:
    """Поиск не подключён: инструмент отвечает «поиск недоступен», S20 не считается."""

    available = False

    def search(self, engine_model: str, query: str) -> list[Passage]:
        return []
