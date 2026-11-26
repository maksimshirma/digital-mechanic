import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

# Колонтитул — блок у верхнего или нижнего края, повторяющийся на большинстве страниц
EDGE_SHARE = 0.12
REPEAT_SHARE = 0.5
MIN_PAGES_FOR_REPEATS = 3


class NoTextLayerError(Exception):
    """В PDF нет текстового слоя (OCR не делаем)."""

    def __init__(self) -> None:
        super().__init__("нет текстового слоя")


@dataclass(frozen=True)
class Block:
    text: str
    bbox: tuple[float, float, float, float]
    font_size: float


@dataclass(frozen=True)
class Page:
    number: int  # по PDF, с 1
    blocks: list[Block]
    tables: list[str] = field(default_factory=list)  # строки таблицы через « | »

    @property
    def text(self) -> str:
        return "\n".join(block.text for block in self.blocks)


def _signature(text: str) -> str:
    # Номера страниц меняются: цифры схлопываются, иначе «стр. 5» и «стр. 6» разные строки
    return re.sub(r"\d+", "#", " ".join(text.split())).lower()


def _inside(bbox: tuple[float, float, float, float], area: pymupdf.Rect) -> bool:
    center = pymupdf.Point((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    return center in area


def _page_tables(page: pymupdf.Page) -> tuple[list[str], list[pymupdf.Rect]]:
    texts, areas = [], []
    for table in page.find_tables().tables:
        rows = [
            " | ".join(" ".join((cell or "").split()) for cell in row) for row in table.extract()
        ]
        text = "\n".join(row for row in rows if row.strip(" |"))
        if text:
            texts.append(text)
            areas.append(pymupdf.Rect(table.bbox))
    return texts, areas


def _page_blocks(page: pymupdf.Page, table_areas: list[pymupdf.Rect]) -> list[Block]:
    blocks = []
    for raw in page.get_text("dict")["blocks"]:
        if raw["type"] != 0:
            continue
        lines, sizes = [], []
        for line in raw["lines"]:
            spans = [span for span in line["spans"] if span["text"].strip()]
            if spans:
                lines.append("".join(span["text"] for span in line["spans"]).strip())
                sizes.extend(span["size"] for span in spans)
        text = "\n".join(lines).strip()
        bbox = tuple(raw["bbox"])
        if text and not any(_inside(bbox, area) for area in table_areas):
            blocks.append(Block(text, bbox, max(sizes)))
    return blocks


def _at_edge(block: Block, height: float) -> bool:
    top, bottom = block.bbox[1], block.bbox[3]
    return bottom <= height * EDGE_SHARE or top >= height * (1 - EDGE_SHARE)


def _drop_running_blocks(pages: list[Page], heights: list[float]) -> list[Page]:
    if len(pages) < MIN_PAGES_FOR_REPEATS:
        return pages
    seen: Counter[str] = Counter()
    for page, height in zip(pages, heights, strict=True):
        seen.update({_signature(b.text) for b in page.blocks if _at_edge(b, height)})
    running = {sig for sig, count in seen.items() if count >= len(pages) * REPEAT_SHARE}
    return [
        Page(
            page.number,
            [b for b in page.blocks if not (_at_edge(b, height) and _signature(b.text) in running)],
        )
        for page, height in zip(pages, heights, strict=True)
    ]


def read_pages(path: Path) -> list[Page]:
    """Постраничный текст PDF без колонтитулов и номеров страниц.

    Страница без текстового слоя остаётся пустой; PDF без текста совсем — `NoTextLayerError`.
    """
    with pymupdf.open(path) as pdf:
        pages = []
        for number, page in enumerate(pdf, start=1):
            tables, areas = _page_tables(page)
            pages.append(Page(number, _page_blocks(page, areas), tables))
        heights = [page.rect.height for page in pdf]
    pages = _drop_running_blocks(pages, heights)
    if not any(page.text.strip() or page.tables for page in pages):
        raise NoTextLayerError
    return pages
