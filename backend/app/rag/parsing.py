from pathlib import Path

from app.rag.chunking import chunk_pages
from app.rag.figures import attach_figures, extract_figures
from app.rag.pages import read_pages
from app.rag.sections import resolve_sections
from app.rag.types import Chunk

# Версия разбора: растёт при изменении разбора и нарезки; индекс с другой версией пересобирается
PARSE_VERSION = 5


def parse_pdf(
    path: Path, document_id: str, engine_models: tuple[str, ...], figures_dir: Path
) -> list[Chunk]:
    """PDF -> фрагменты с разделом и рисунками. Нет текстового слоя — `NoTextLayerError`."""
    pages = read_pages(path)
    chunks = chunk_pages(pages, document_id, engine_models, resolve_sections(path, pages))
    return attach_figures(chunks, extract_figures(path, figures_dir))
