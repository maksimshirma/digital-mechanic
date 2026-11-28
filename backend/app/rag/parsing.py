from dataclasses import dataclass
from pathlib import Path

from app.rag.chunking import chunk_pages
from app.rag.figures import extract_figures
from app.rag.pages import read_pages
from app.rag.sections import resolve_sections
from app.rag.types import Chunk, Figure

# Версия разбора: растёт при изменении разбора и нарезки; индекс с другой версией пересобирается
PARSE_VERSION = 6


@dataclass(frozen=True)
class ParsedDocument:
    """Разобранный PDF: фрагменты текста и рисунки хранятся отдельно друг от друга."""

    chunks: list[Chunk]
    figures: list[Figure]


def parse_document(
    path: Path, document_id: str, engine_models: tuple[str, ...], figures_dir: Path
) -> ParsedDocument:
    """PDF -> фрагменты с разделом и рисунки с описанием; без текстового слоя — ошибка."""
    pages = read_pages(path)
    sections = resolve_sections(path, pages)
    chunks = chunk_pages(pages, document_id, engine_models, sections)
    by_page = extract_figures(path, figures_dir, pages, sections)
    return ParsedDocument(chunks, [f for number in sorted(by_page) for f in by_page[number]])


def parse_pdf(
    path: Path, document_id: str, engine_models: tuple[str, ...], figures_dir: Path
) -> list[Chunk]:
    """Только фрагменты текста PDF; рисунки сохраняются в `figures_dir` тем же разбором."""
    return parse_document(path, document_id, engine_models, figures_dir).chunks
