from pathlib import Path

from app.config.manuals import ManualsConfig

MAX_PAGE_CHARS = 6000


class PageTexts:
    """Текст страницы PDF руководства по названию документа и номеру страницы (с 1)."""

    def __init__(self, manuals: ManualsConfig, source_dir: Path) -> None:
        self._files = {entry.title: source_dir / entry.file for entry in manuals.manuals}
        self._open: dict[str, object] = {}

    def text(self, title: str, page: int) -> str:
        import pymupdf

        path = self._files.get(title)
        if path is None or not path.is_file():
            return ""
        if title not in self._open:
            self._open[title] = pymupdf.open(path)
        document = self._open[title]
        if not 1 <= page <= document.page_count:  # type: ignore[attr-defined]
            return ""
        raw = document[page - 1].get_text()  # type: ignore[index]
        return " ".join(raw.split())[:MAX_PAGE_CHARS]

    def close(self) -> None:
        for document in self._open.values():
            document.close()  # type: ignore[attr-defined]
        self._open.clear()
