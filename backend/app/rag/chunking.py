from app.rag.pages import Page
from app.rag.types import Chunk

CHUNK_WORDS = 300
OVERLAP_WORDS = 50


def _windows(words: list[str]) -> list[list[str]]:
    windows = []
    start = 0
    while start < len(words):
        end = min(start + CHUNK_WORDS, len(words))
        windows.append(words[start:end])
        if end == len(words):
            break
        start = end - OVERLAP_WORDS
    return windows


def chunk_page(
    page: Page, document_id: str, engine_models: tuple[str, ...], section: str = ""
) -> list[Chunk]:
    """Фрагменты одной страницы: текст окнами, каждая таблица целиком одним фрагментом."""

    def make(text: str) -> Chunk:
        return Chunk(
            text=text,
            document_id=document_id,
            page=page.number,
            section=section,
            engine_models=engine_models,
        )

    chunks = [make(" ".join(window)) for window in _windows(page.text.split())]
    chunks.extend(make(table) for table in page.tables)
    return chunks


def chunk_pages(
    pages: list[Page],
    document_id: str,
    engine_models: tuple[str, ...],
    sections: dict[int, str] | None = None,
) -> list[Chunk]:
    """Фрагмент не пересекает границу страницы: каждая страница режется отдельно."""
    sections = sections or {}
    return [
        c
        for page in pages
        for c in chunk_page(page, document_id, engine_models, sections.get(page.number, ""))
    ]
