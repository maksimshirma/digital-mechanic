import re
from collections import Counter
from collections.abc import Collection
from pathlib import Path

import pymupdf
import Stemmer

from app.rag.pages import Block, Page
from app.rag.types import Figure

Rect = pymupdf.Rect
Digests = tuple[str, ...]

DPI = 150  # разрешение, в котором рисунок рендерится в PNG
MIN_FIGURE_SIDE = 100  # пикселей в PNG: короче — значок или полоса, а не рисунок
GLUE_GAP = 2.0  # пт: картинки с таким зазором и меньше — части одного рисунка
CAPTION = re.compile(r"^(рис\.?|рисунок|fig\.?|figure)\s*\d", re.IGNORECASE)
_HAS_CAPTION_WORD = re.compile(r"\b(рис|fig)", re.IGNORECASE)
CAPTION_REACH = 150.0  # пт от рисунка до подписи по вертикали и по горизонтали
COLUMN_SHARE = 0.55  # рисунок шире этой доли страницы занимает всю ширину, уже — одну колонку
VECTOR_MIN_AREA = 0.05  # доля страницы: меньшая область линий — не рисунок
FRAME_AREA = 0.7  # область линий на таком куске страницы — рамка листа
LONG_LINE = 0.8  # линия длиннее этой доли страницы — сторона рамки или разделитель, не рисунок
VECTOR_MARGIN = 6.0  # пт: поля вокруг векторного рисунка, чтобы не обрезать выноски
OVERLAP_SHARE = 0.5  # область линий, лежащая в таблице или в картинке, рисунком не считается
CAPTION_WORDS = 40
NEARBY_REACH = 60.0  # пт под рисунком, в которых ищется текст для описания
NEARBY_MIN_WORDS = 12  # короткий блок («5 ПРЕДУПРЕЖДЕНИЕ») дополняется следующим
HEADING_WORDS = 20
HEADING_GAP = 6.0  # пт: блоки заголовка модуля, набранные в несколько строк
EMPTY_PAGE_WORDS = 5  # на странице-картинке слов не больше: номер страницы и всё
LOOKBACK_PAGES = 3  # на пустой странице описание берётся с предыдущей страницы с текстом
RUNNING_SHARE = 0.5  # картинка в одном месте на такой доле страниц — логотип, не рисунок
RUNNING_MIN_PAGES = 5
# Подбор рисунка: номер «рис. 8» и слова запроса
# Номер может быть составным: «Рис. 2.1», «Рисунок 4.13»
FIGURE_NUMBER = re.compile(r"(?:рис\w*|fig\w*)\.?\s*(\d+(?:\.\d+)*)", re.IGNORECASE)
_WORD = re.compile(r"[а-яёa-z]{3,}", re.IGNORECASE)
# Слова просьбы, а не названия рисунка
_REQUEST_STEMS = {
    "рисунок",
    "рисунк",
    "рис",
    "пожалуйст",
    "нужн",
    "покаж",
    "пришл",
    "показа",
    "схем",
    "картинк",
    "изображен",
}
_STEMMER = Stemmer.Stemmer("russian")


def _clip(text: str, words: int) -> str:
    return " ".join(text.split()[:words])


def _union(a: Rect, b: Rect) -> Rect:
    return Rect(min(a.x0, b.x0), min(a.y0, b.y0), max(a.x1, b.x1), max(a.y1, b.y1))


def _glue(items: list[tuple[Rect, Digests]]) -> list[tuple[Rect, Digests]]:
    """Картинки, которые касаются или перекрываются (зазор ≤ 2 пт), по цепочке — в одну."""
    parent = list(range(len(items)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, (a, _) in enumerate(items):
        for j in range(i + 1, len(items)):
            b = items[j][0]
            near_x = a.x0 - GLUE_GAP <= b.x1 and b.x0 - GLUE_GAP <= a.x1
            near_y = a.y0 - GLUE_GAP <= b.y1 and b.y0 - GLUE_GAP <= a.y1
            if near_x and near_y:
                parent[find(j)] = find(i)
    groups: dict[int, tuple[Rect, list[str]]] = {}
    for i, (rect, digests) in enumerate(items):
        root = find(i)
        if root in groups:
            groups[root] = (_union(groups[root][0], rect), [*groups[root][1], *digests])
        else:
            groups[root] = (Rect(rect), list(digests))
    return [(rect, tuple(sorted(digests))) for rect, digests in groups.values()]


def _inside_page(bbox, page_rect: Rect) -> Rect:
    return Rect(
        max(bbox[0], page_rect.x0),
        max(bbox[1], page_rect.y0),
        min(bbox[2], page_rect.x1),
        min(bbox[3], page_rect.y1),
    )


def _big_enough(rect: Rect) -> bool:
    """Короткая сторона области в PNG 150 dpi не меньше 100 пикселей."""
    return min(rect.width, rect.height) * DPI / 72 >= MIN_FIGURE_SIDE


def _raster_regions(page: pymupdf.Page) -> list[tuple[Rect, Digests]]:
    """Области встроенных картинок страницы после склейки: (область, отпечатки картинок)."""
    items = []
    for info in page.get_image_info(hashes=True):
        rect = _inside_page(info["bbox"], page.rect)
        if rect.width >= 1 and rect.height >= 1:
            items.append((rect, ((info.get("digest") or b"").hex(),)))
    return _glue(items)


def _signature(rect: Rect, digests: Digests) -> tuple:
    return (
        round(rect.x0 / 4),
        round(rect.y0 / 4),
        round(rect.width / 4),
        round(rect.height / 4),
        digests,
    )


def _running(regions_by_page: dict[int, list[tuple[Rect, Digests]]]) -> set[tuple]:
    """Одинаковые картинки в одном месте на большинстве страниц: логотипы, фоны, колонтитулы."""
    if len(regions_by_page) < RUNNING_MIN_PAGES:
        return set()
    seen: Counter[tuple] = Counter()
    for regions in regions_by_page.values():
        seen.update({_signature(rect, digests) for rect, digests in regions})
    limit = max(RUNNING_MIN_PAGES, len(regions_by_page) * RUNNING_SHARE)
    return {sig for sig, count in seen.items() if count >= limit}


def _same_column(region: Rect, other: Rect, page: Rect) -> bool:
    """Подпись в той же колонке страницы, что и рисунок; широкий рисунок занимает всю ширину."""
    if region.width >= page.width * COLUMN_SHARE:
        return True
    middle = page.x0 + page.width / 2
    return ((region.x0 + region.x1) / 2 < middle) == ((other.x0 + other.x1) / 2 < middle)


def _distance(region: Rect, other: Rect, page: Rect) -> float | None:
    """Расстояние от рисунка до подписи или None, если дальше 150 пт.

    Подпись сверху, снизу или сбоку; по диагонали — только в той же колонке страницы.
    """
    dx = max(0.0, region.x0 - other.x1, other.x0 - region.x1)
    dy = max(0.0, region.y0 - other.y1, other.y0 - region.y1)
    if dx > CAPTION_REACH or dy > CAPTION_REACH:
        return None
    if dx > 0 and dy > 0 and not _same_column(region, other, page):
        return None
    return dx + dy


def _table_rects(page: pymupdf.Page) -> list[Rect]:
    try:
        return [Rect(t.bbox) for t in page.find_tables().tables]
    except Exception:  # noqa: BLE001 - таблицы нужны только для отсева, разбор не должен падать
        return []


def _share_inside(rect: Rect, outer: Rect) -> float:
    inner = _inside_page(tuple(rect), outer)
    area = rect.width * rect.height
    if not area or inner.width <= 0 or inner.height <= 0:
        return 0.0
    return inner.width * inner.height / area


def _captions(page: pymupdf.Page, tables: list[Rect]) -> list[tuple[Rect, str]]:
    """Подписи «Рис. N»: блоки страницы вне таблиц; подпись в таблице — заголовок столбца."""
    found = []
    for x0, y0, x1, y1, text, *_ in page.get_text("blocks"):
        flat = " ".join(text.split())
        if not CAPTION.match(flat):
            continue
        centre = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
        if any(centre in table for table in tables):
            continue
        found.append((Rect(x0, y0, x1, y1), _clip(flat, CAPTION_WORDS)))
    return found


def _pairs(
    regions: list[Rect], captions: list[tuple[Rect, str]], page: Rect
) -> list[tuple[float, int, int]]:
    pairs = []
    for r, region in enumerate(regions):
        for c, (rect, _) in enumerate(captions):
            distance = _distance(region, rect, page)
            if distance is not None:
                pairs.append((distance, r, c))
    return sorted(pairs)


def _assign(regions: list[Rect], captions: list[tuple[Rect, str]], page: Rect) -> dict[int, int]:
    """Рисунок -> подпись: сначала по одной подписи на рисунок по возрастанию расстояния.

    Части одного рисунка, не склеенные в одно изображение, делят подпись: рисунок без своей
    подписи берёт ближайшую из досягаемых.
    """
    pairs = _pairs(regions, captions, page)
    taken: dict[int, int] = {}
    used: set[int] = set()
    for _, r, c in pairs:
        if r not in taken and c not in used:
            taken[r] = c
            used.add(c)
    for _, r, c in pairs:
        taken.setdefault(r, c)
    return taken


def _vector_regions(
    page: pymupdf.Page,
    captions: list[tuple[Rect, str]],
    free: list[int],
    busy: list[Rect],
    tables: list[Rect],
) -> list[tuple[Rect, int]]:
    """Рисунок из линий для подписи без картинки: ближайшая к подписи область линий страницы.

    Рамка листа, таблицы и области, занятые картинками, не считаются; площадь ≥ 5% страницы.
    """
    page_area = page.rect.width * page.rect.height
    # Стороны рамки и длинные разделители склеили бы с собой всё, что лежит внутри них
    drawings = [
        d
        for d in page.get_drawings()
        if d["rect"].width < page.rect.width * LONG_LINE
        and d["rect"].height < page.rect.height * LONG_LINE
    ]
    clusters = []
    for rect in page.cluster_drawings(drawings=drawings):
        area = rect.width * rect.height
        if area < page_area * VECTOR_MIN_AREA or area >= page_area * FRAME_AREA:
            continue
        if any(_share_inside(rect, other) >= OVERLAP_SHARE for other in [*tables, *busy]):
            continue
        clusters.append(rect)
    pairs = []
    for index in free:
        for k, cluster in enumerate(clusters):
            distance = _distance(cluster, captions[index][0], page.rect)
            if distance is not None:
                pairs.append((distance, k, index))
    chosen: list[tuple[Rect, int]] = []
    used_clusters: set[int] = set()
    used_captions: set[int] = set()
    for _, k, index in sorted(pairs):
        if k in used_clusters or index in used_captions:
            continue
        used_clusters.add(k)
        used_captions.add(index)
        c = clusters[k]
        padded = (
            c.x0 - VECTOR_MARGIN,
            c.y0 - VECTOR_MARGIN,
            c.x1 + VECTOR_MARGIN,
            c.y1 + VECTOR_MARGIN,
        )
        chosen.append((_inside_page(padded, page.rect), index))
    return chosen


def _module_heading(blocks: list[Block]) -> str:
    """Заголовок модуля: первые блоки страницы под колонтитулом, набранные подряд одним шрифтом."""
    ordered = sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0]))
    if not ordered:
        return ""
    first = ordered[0]
    parts, bottom = [first.text], first.bbox[3]
    for block in ordered[1:]:
        same_size = abs(block.font_size - first.font_size) <= 0.5
        if not same_size or block.bbox[1] - bottom > HEADING_GAP:
            break
        parts.append(block.text)
        bottom = max(bottom, block.bbox[3])
    heading = " ".join(" ".join(parts).split())
    return heading if len(heading.split()) <= HEADING_WORDS else ""


def _nearby_text(page: pymupdf.Page, rect: Rect, tables: list[Rect]) -> str:
    """Ближайший блок текста под рисунком, при коротком — вместе со следующим; до 40 слов."""
    below = []
    for x0, y0, x1, y1, text, _, kind in page.get_text("blocks"):
        flat = " ".join(text.split())
        if kind != 0 or not flat or CAPTION.match(flat):
            continue
        if y0 < rect.y1 - 2 or y0 - rect.y1 > NEARBY_REACH:
            continue
        overlap = min(x1, rect.x1) - max(x0, rect.x0)
        if overlap < 0.2 * min(x1 - x0, rect.width):
            continue
        centre = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
        if any(centre in table for table in tables):
            continue
        below.append((y0, flat))
    words: list[str] = []
    for _, flat in sorted(below):
        words += flat.split()
        if len(words) >= NEARBY_MIN_WORDS:
            break
    return " ".join(words[:CAPTION_WORDS])


def _words(blocks: list[Block]) -> int:
    return sum(len(block.text.split()) for block in blocks)


def _previous_text(blocks_by_page: dict[int, list[Block]], number: int) -> str:
    """Текст ближайшей страницы с текстом выше пустой страницы-картинки; до 40 слов.

    Карта дефектации с рисунком на отдельных листах названа на странице перед рисунком.
    """
    for back in range(1, LOOKBACK_PAGES + 1):
        blocks = blocks_by_page.get(number - back, [])
        if _words(blocks) > EMPTY_PAGE_WORDS:
            ordered = sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0]))
            return _clip(" ".join(block.text for block in ordered), CAPTION_WORDS)
    return ""


def describe(caption: str | None, heading: str, section: str, nearby: str) -> str:
    """Описание рисунка: подпись; без неё — заголовок модуля или раздела и текст под рисунком."""
    if caption:
        return caption
    parts: list[str] = []
    for part in (heading or section, nearby):
        if part and part.casefold() not in {p.casefold() for p in parts}:
            parts.append(part)
    return ". ".join(parts)


def _page_figures(
    page: pymupdf.Page, raster: list[Rect]
) -> tuple[list[tuple[Rect, str | None]], list[Rect] | None]:
    """Рисунки страницы: (область, подпись | None) и таблицы страницы (None — не искали)."""
    raster = [region for region in raster if _big_enough(region)]
    if not _HAS_CAPTION_WORD.search(page.get_text("text")):
        return [(region, None) for region in raster], None
    tables = _table_rects(page)
    captions = _captions(page, tables)
    assigned = _assign(raster, captions, page.rect)
    figures: list[tuple[Rect, str | None]] = [
        (region, captions[assigned[r]][1] if r in assigned else None)
        for r, region in enumerate(raster)
    ]
    used = set(assigned.values())
    free = [c for c in range(len(captions)) if c not in used]
    if free:
        for region, index in _vector_regions(page, captions, free, raster, tables):
            if _big_enough(region):
                figures.append((region, captions[index][1]))
    return figures, tables


def extract_figures(
    path: Path,
    out_dir: Path,
    pages: list[Page] | None = None,
    sections: dict[int, str] | None = None,
) -> dict[int, list[Figure]]:
    """Рисунки PDF в PNG (150 dpi); ключ — страница по PDF.

    Картинки, которые касаются друг друга, склеиваются в один рисунок; рисунок из линий у подписи
    «Рис. N» без картинки рендерится по области линий. Описание — подпись, а без неё заголовок
    модуля или раздела и текст под рисунком; `pages` и `sections` нужны только описаниям.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    blocks = {page.number: page.blocks for page in pages or []}
    sections = sections or {}
    figures: dict[int, list[Figure]] = {}
    with pymupdf.open(path) as pdf:
        regions = {number: _raster_regions(page) for number, page in enumerate(pdf, start=1)}
        running = _running(regions)
        for number, page in enumerate(pdf, start=1):
            raster = [
                rect
                for rect, digests in regions[number]
                if _signature(rect, digests) not in running
            ]
            found, tables = _page_figures(page, raster)
            found.sort(key=lambda item: (round(item[0].y0), item[0].x0))
            heading = _module_heading(blocks.get(number, []))
            section = sections.get(number, "")
            index = 0
            for rect, caption in found:
                pixmap = page.get_pixmap(clip=rect, dpi=DPI)
                if min(pixmap.width, pixmap.height) < MIN_FIGURE_SIDE:
                    continue
                index += 1
                target = out_dir / f"p{number:04d}-{index}.png"
                pixmap.save(target)
                nearby = ""
                if not caption:
                    tables = _table_rects(page) if tables is None else tables
                    nearby = _nearby_text(page, rect, tables)
                    if not nearby and _words(blocks.get(number, [])) <= EMPTY_PAGE_WORDS:
                        nearby = _previous_text(blocks, number)
                description = describe(caption, heading, section, nearby)
                figures.setdefault(number, []).append(
                    Figure(number, target, caption, description, section)
                )
    return figures


def caption_number(caption: str | None) -> str | None:
    """Номер рисунка из начала подписи: «Рис. 8. Проверка» -> «8»."""
    match = FIGURE_NUMBER.match(caption or "")
    return match.group(1) if match else None


def query_number(query: str) -> str | None:
    match = FIGURE_NUMBER.search(query)
    return match.group(1) if match else None


def _stems(text: str) -> set[str]:
    return set(_STEMMER.stemWords([w.casefold() for w in _WORD.findall(text)])) - _REQUEST_STEMS


def query_words(query: str) -> list[str]:
    """Слова запроса без просьбы («покажи рисунок») и без номера: что именно нарисовано."""
    text = FIGURE_NUMBER.sub(" ", query)
    return [
        word
        for word in _WORD.findall(text)
        if _STEMMER.stemWord(word.casefold()) not in _REQUEST_STEMS
    ]


def rank_numbered(
    query: str,
    figures: list[tuple[str, Figure]],
    prefer: Collection[tuple[str, int]],
    titles: dict[str, str],
) -> list[tuple[str, Figure]]:
    """Рисунки с номером из запроса в подписи.

    Первыми — со страниц, которые агент уже нашёл поиском (`prefer`: документ, страница), затем
    по доле слов запроса в описании, затем в порядке документа. Нет номера — пустой список.
    """
    number = query_number(query)
    if number is None:
        return []
    words = _stems(FIGURE_NUMBER.sub(" ", query))
    scored = []
    for place, (document_id, figure) in enumerate(figures):
        if caption_number(figure.caption) != number:
            continue
        share = len(words & _stems(figure.description)) / len(words) if words else 0.0
        found_by_search = (titles.get(document_id), figure.page) in prefer
        scored.append((not found_by_search, -share, place, document_id, figure))
    scored.sort(key=lambda item: item[:3])
    return [(document_id, figure) for *_, document_id, figure in scored]
