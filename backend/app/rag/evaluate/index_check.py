from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.config.manuals import ManualsConfig
from app.rag.starter import starter_document_id
from app.rag.store import NumpyBm25Store

MIN_PAGE_WORDS = 30  # страница с таким числом слов и меньше не считается страницей с текстом
EDGE_SHARE = 0.12  # колонтитулы: полоса у верхнего и нижнего края не считается


@dataclass(frozen=True)
class IndexCheck:
    """Состояние индекса одного PDF: страницы с текстом, потерянные страницы, таблицы."""

    title: str
    text_pages: int
    lost_pages: list[int]
    table_chunks: int
    figures: int = 0
    described: int = 0  # рисунков с описанием: подписью или заголовком и текстом рядом


def text_pages(path: Path) -> list[int]:
    """Номера страниц (с 1) больше 30 слов без колонтитулов: независимо от разбора индекса."""
    pages = []
    with pymupdf.open(path) as pdf:
        for page in pdf:
            top, bottom = page.rect.height * EDGE_SHARE, page.rect.height * (1 - EDGE_SHARE)
            words = sum(
                len(block[4].split())
                for block in page.get_text("blocks")
                if block[6] == 0 and block[3] > top and block[1] < bottom
            )
            if words > MIN_PAGE_WORDS:
                pages.append(page.number + 1)
    return pages


def check_index(
    manuals: ManualsConfig, source_dir: Path, store: NumpyBm25Store
) -> list[IndexCheck]:
    checks = []
    for entry in manuals.manuals:
        document_id = starter_document_id(entry.file)
        chunks = [c for c in store._chunks if c.document_id == document_id]
        figures = [figure for _, figure in store.figures({document_id})]
        indexed = {c.page for c in chunks}
        pages = text_pages(source_dir / entry.file)
        checks.append(
            IndexCheck(
                entry.title,
                len(pages),
                [n for n in pages if n not in indexed],
                sum(c.is_table for c in chunks),
                len(figures),
                sum(bool(f.description) for f in figures),
            )
        )
    return checks


def render_index_check(checks: list[IndexCheck]) -> str:
    lines = [
        "| Документ | Страниц с текстом | Потеряно | Табличных фрагментов "
        "| Рисунков | С описанием |",
        "|---|---|---|---|---|---|",
    ]
    for c in checks:
        lost = f"{len(c.lost_pages)}" + (
            f" ({', '.join(map(str, c.lost_pages[:10]))}…)" if c.lost_pages else ""
        )
        share = f"{c.described / c.figures:.0%} ({c.described})" if c.figures else "—"
        lines.append(
            f"| {c.title} | {c.text_pages} | {lost} | {c.table_chunks} | {c.figures} | {share} |"
        )
    return "\n".join(lines) + "\n"
