import re
from dataclasses import dataclass

CHUNK_WORDS = 150  # предел слов фрагмента-таблицы, как у обычного текста
_DIGIT = re.compile(r"\d")
_TITLE_MAX_WORDS = 20
_TITLE_GAP = 40.0  # пунктов между заголовком и таблицей, если он не начинается с «Таблица»
_TITLE_GAP_NAMED = 120.0


@dataclass(frozen=True)
class Table:
    """Таблица страницы: непустые строки без переносов в ячейках и заголовок над ней."""

    rows: list[list[str]]
    bbox: tuple[float, float, float, float]
    title: str = ""

    @property
    def columns(self) -> int:
        return max((len(row) for row in self.rows), default=0)


@dataclass(frozen=True)
class TableContext:
    """Шапка и заголовок последней таблицы страницы: у продолжения на следующей их нет."""

    header: list[str]
    title: str
    columns: int
    page: int


def has_header(rows: list[list[str]]) -> bool:
    """Шапка — первая строка без чисел."""
    return bool(rows) and not any(_DIGIT.search(cell) for cell in rows[0])


def find_title(bbox: tuple[float, float, float, float], blocks: list[tuple[str, tuple]]) -> str:
    """Заголовок: ближайший блок над таблицей с «Таблица» или короткий блок прямо над ней."""
    above = sorted(
        ((bbox[1] - b[3], " ".join(text.split())) for text, b in blocks if b[3] <= bbox[1] + 2),
        key=lambda item: item[0],
    )
    for gap, text in above:
        if gap > _TITLE_GAP_NAMED:
            break
        if text.casefold().startswith("таблица"):
            return text
    if above and above[0][0] <= _TITLE_GAP and len(above[0][1].split()) <= _TITLE_MAX_WORDS:
        return above[0][1]
    return ""


def _row_text(cells: list[str], header: list[str] | None) -> str:
    if header is None:
        return "; ".join(cell for cell in cells if cell)
    head = cells[0] if cells else ""
    parts = [
        f"{name}: {cell}" if name else cell
        for name, cell in zip(header[1:], cells[1:], strict=False)
        if cell
    ]
    body = "; ".join(parts)
    return f"{head} — {body}" if head and body else head or body


def _filled(rows: list[list[str]]) -> list[list[str]]:
    """Объединённая ячейка первого столбца: пустая берёт значение строки выше."""
    result, previous = [], ""
    for row in rows:
        if row and not row[0] and any(row[1:]):
            row = [previous, *row[1:]]
        elif row and row[0]:
            previous = row[0]
        result.append(row)
    return result


def table_texts(
    table: Table, previous: TableContext | None, page: int
) -> tuple[list[str], TableContext | None]:
    """Фрагменты таблицы (группы строк ≤ 150 слов) и контекст для продолжения на след. странице."""
    rows = table.rows
    if has_header(rows):
        header, title, body = rows[0], table.title, rows[1:]
    elif previous and previous.page == page - 1 and previous.columns == table.columns:
        header, title, body = previous.header, previous.title or table.title, rows
    else:
        header, title, body = None, table.title, rows
    lines = [text for row in _filled(body) if (text := _row_text(row, header))]
    context = TableContext(header, title, table.columns, page) if header is not None else None
    return _groups(title, lines), context


def _groups(title: str, lines: list[str]) -> list[str]:
    """Строки группами: у каждой группы заголовок таблицы, слов не больше предела."""
    groups: list[list[str]] = []
    size = 0
    for line in lines:
        words = len(line.split())
        if not groups or size + words > CHUNK_WORDS - len(title.split()):
            groups.append([])
            size = 0
        groups[-1].append(line)
        size += words
    prefix = [title] if title else []
    return ["\n".join([*prefix, *group]) for group in groups]
