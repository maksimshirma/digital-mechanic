import re
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

import pymupdf

from app.rag.tables import Table, find_title

# Колонтитул — блок у верхнего или нижнего края, повторяющийся на большинстве страниц
EDGE_SHARE = 0.12
REPEAT_SHARE = 0.5
MIN_PAGES_FOR_REPEATS = 3
# Таблица-рамка: ГОСТ-рамка со штампом распознаётся как таблица и съедает текст страницы
FRAME_AREA_SHARE = 0.7
FRAME_MAX_CELLS = 2
# Штамп рамки: повёрнутые строки в полосе этой доли высоты и ширины у края страницы
STAMP_EDGE_SHARE = 0.12
HORIZONTAL_DIR = 0.9
VALUE_MAX_CHARS = 25  # значение в списке «подпись — значение»: короткая строка с цифрами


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
    tables: list[Table] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(block.text for block in self.blocks)


def _signature(text: str) -> str:
    # Номера страниц меняются: цифры схлопываются, иначе «стр. 5» и «стр. 6» разные строки
    return re.sub(r"\d+", "#", " ".join(text.split())).lower()


def _inside(bbox: tuple[float, float, float, float], area: pymupdf.Rect) -> bool:
    center = pymupdf.Point((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    return center in area


def _is_frame(bbox: tuple[float, float, float, float], page_rect: pymupdf.Rect, cells: int) -> bool:
    """Рамка страницы, а не таблица: занимает ≥ 70% площади страницы или состоит из 1–2 ячеек."""
    area = max(bbox[2] - bbox[0], 0) * max(bbox[3] - bbox[1], 0)
    return cells <= FRAME_MAX_CELLS or area >= page_rect.width * page_rect.height * FRAME_AREA_SHARE


def _is_value_list(body: list[list[str]]) -> bool:
    """Двухколонная таблица «подпись — короткое значение с цифрами» (моменты, зазоры, размеры).

    Таблицы с текстом в обеих колонках (причина — способ устранения) пересобирать нельзя:
    у них значение не стоит на уровне последней строки подписи.
    """
    if not body or any(len(row) != 2 for row in body):
        return False
    values = [ln.strip() for row in body for ln in row[1].split("\n") if ln.strip()]
    return bool(values) and all(
        len(v) <= VALUE_MAX_CHARS and any(c.isdigit() for c in v) for v in values
    )


def needs_reflow(raw_rows: list[list[str]]) -> bool:
    """Строки таблицы без горизонтальных линий склеены неверно: подпись и значение разъехались.

    Признаки: у строки нет значений, а следующая строка начинается со строчной буквы
    (продолжение подписи); или в теле одна ячейка-«мешок» с несколькими строками подписей,
    у которых значений меньше, чем строк.
    """
    body = [[cell or "" for cell in row] for row in raw_rows[1:]]
    if not _is_value_list(body):
        return False
    for row, following in zip(body, body[1:], strict=False):
        first = (following[0] if following else "").lstrip()
        if row and row[0].strip() and not any(c.strip() for c in row[1:]) and first[:1].islower():
            return True
    for row in body:
        lines = [len([ln for ln in cell.split("\n") if ln.strip()]) for cell in row]
        if len(lines) > 1 and lines[0] >= 3 and max(lines[1:]) < lines[0]:
            return True
    return False


def _reflow_body(page: pymupdf.Page, table) -> list[list[str]] | None:
    """Тело таблицы по координатам слов: подпись копится строками, строка кончается значением.

    Значение стоит на уровне последней строки подписи, поэтому строки подписи выше него
    принадлежат ему. Колонки — по границам ячеек шапки.
    """
    header_cells = [c for c in table.rows[0].cells if c]
    if len(header_cells) < 2:
        return None
    edges = sorted({c[0] for c in header_cells})[1:]
    header_bottom = table.rows[0].bbox[3]
    words = [
        w
        for w in page.get_text("words", clip=pymupdf.Rect(table.bbox))
        if (w[1] + w[3]) / 2 > header_bottom
    ]
    if not words:
        return None
    lines: list[list[tuple]] = []
    for word in sorted(words, key=lambda w: (round((w[1] + w[3]) / 2), w[0])):
        centre = (word[1] + word[3]) / 2
        if lines and abs(centre - (lines[-1][0][1] + lines[-1][0][3]) / 2) <= 3:
            lines[-1].append(word)
        else:
            lines.append([word])
    rows: list[list[str]] = []
    pending: list[str] = []
    for line in lines:
        cells = [""] * (len(edges) + 1)
        for word in sorted(line, key=lambda w: w[0]):
            index = sum(word[0] >= edge - 2 for edge in edges)
            cells[index] = f"{cells[index]} {word[4]}".strip()
        if any(cells[1:]):
            label = " ".join([*pending, cells[0]]).strip()
            rows.append([label, *cells[1:]])
            pending = []
        elif cells[0]:
            pending.append(cells[0])
    if pending and rows:
        rows[-1][0] = " ".join([rows[-1][0], *pending])
    elif pending:
        rows.append([" ".join(pending), *[""] * len(edges)])
    return rows


def _page_tables(page: pymupdf.Page) -> tuple[list[Table], list[pymupdf.Rect]]:
    tables, areas = [], []
    for table in page.find_tables().tables:
        extracted = table.extract()
        if _is_frame(table.bbox, page.rect, sum(len(row) for row in extracted)):
            continue  # текст рамки остаётся обычными блоками
        rows = [[" ".join((cell or "").split()) for cell in row] for row in extracted]
        if needs_reflow(extracted):
            body = _reflow_body(page, table)
            if body is not None:
                rows = [rows[0], *body]
        rows = [row for row in rows if any(row)]
        if rows:
            tables.append(Table(rows, tuple(table.bbox)))
            areas.append(pymupdf.Rect(table.bbox))
    return tables, areas


def _is_stamp_line(line: dict, page_rect: pymupdf.Rect) -> bool:
    """Повёрнутая строка у края страницы: штамп ГОСТ-рамки, а не содержимое."""
    if abs(line["dir"][0]) >= HORIZONTAL_DIR:
        return False
    x0, y0, x1, y1 = line["bbox"]
    edge_x, edge_y = page_rect.width * STAMP_EDGE_SHARE, page_rect.height * STAMP_EDGE_SHARE
    return (
        x1 <= page_rect.x0 + edge_x
        or x0 >= page_rect.x1 - edge_x
        or y1 <= page_rect.y0 + edge_y
        or y0 >= page_rect.y1 - edge_y
    )


def _page_blocks(page: pymupdf.Page, table_areas: list[pymupdf.Rect]) -> list[Block]:
    blocks = []
    for raw in page.get_text("dict")["blocks"]:
        if raw["type"] != 0:
            continue
        lines, sizes = [], []
        for line in raw["lines"]:
            if _is_stamp_line(line, page.rect):
                continue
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
            page.tables,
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
            blocks = _page_blocks(page, areas)
            located = [(b.text, b.bbox) for b in blocks]
            tables = [replace(t, title=find_title(t.bbox, located)) for t in tables]
            pages.append(Page(number, blocks, tables))
        heights = [page.rect.height for page in pdf]
    pages = _drop_running_blocks(pages, heights)
    if not any(page.text.strip() or page.tables for page in pages):
        raise NoTextLayerError
    return pages
