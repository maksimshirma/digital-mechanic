from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Figure:
    """Рисунок страницы, вырезанный при индексации."""

    page: int
    path: Path
    caption: str | None = None
    # Подпись, а без неё заголовок модуля или раздела и текст под рисунком: по ней идёт поиск
    description: str = ""
    section: str = ""
    context: str = ""  # «<документ>. <раздел>.»: только для поиска

    @property
    def id(self) -> str:
        """Идентификатор для ссылки `/api/figures/{id}`: документ и имя файла рисунка."""
        return f"{self.path.parent.name}~{self.path.stem}"

    @property
    def search_text(self) -> str:
        """Текст для эмбеддинга и поиска по словам: контекст документа и раздела плюс описание."""
        return f"{self.context}\n{self.description}" if self.context else self.description


@dataclass(frozen=True)
class Chunk:
    """Фрагмент руководства: единица индекса и ссылки «документ, стр.»."""

    text: str
    document_id: str
    page: int  # номер страницы по PDF, с 1
    section: str  # может быть пустым
    engine_models: tuple[str, ...]
    is_table: bool = False
    context: str = ""  # «<документ>. <раздел>.»: только для поиска, агенту не показывается

    @property
    def search_text(self) -> str:
        """Текст для эмбеддинга и поиска по словам: контекст документа и раздела плюс сам текст."""
        return f"{self.context}\n{self.text}" if self.context else self.text
