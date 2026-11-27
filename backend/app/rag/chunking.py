from app.rag.pages import Page
from app.rag.tables import TableContext, table_texts
from app.rag.types import Chunk

CHUNK_WORDS = 150
OVERLAP_WORDS = 30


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
    page: Page,
    document_id: str,
    engine_models: tuple[str, ...],
    section: str = "",
    tables: list[str] | None = None,
) -> list[Chunk]:
    """Фрагменты одной страницы: текст окнами, каждая таблица целиком одним фрагментом."""

    def make(text: str, is_table: bool = False) -> Chunk:
        return Chunk(
            text=text,
            document_id=document_id,
            page=page.number,
            section=section,
            engine_models=engine_models,
            is_table=is_table,
        )

    chunks = [make(" ".join(window)) for window in _windows(page.text.split())]
    if tables is None:
        tables = [
            text for table in page.tables for text in table_texts(table, None, page.number)[0]
        ]
    chunks.extend(make(text, is_table=True) for text in tables)
    return chunks


def chunk_pages(
    pages: list[Page],
    document_id: str,
    engine_models: tuple[str, ...],
    sections: dict[int, str] | None = None,
) -> list[Chunk]:
    """Фрагмент не пересекает границу страницы: каждая страница режется отдельно."""
    sections = sections or {}
    chunks: list[Chunk] = []
    context: TableContext | None = None
    for page in pages:
        texts: list[str] = []
        for table in page.tables:
            table_chunks, context = table_texts(table, context, page.number)
            texts += table_chunks
        chunks += chunk_page(
            page, document_id, engine_models, sections.get(page.number, ""), tables=texts
        )
    return chunks
