import re
from collections import Counter
from pathlib import Path

import pymupdf

from app.rag.pages import Page

HEADING_SIZE_RATIO = 1.2
HEADING_MAX_WORDS = 12
# «2» или «658.1012020» — номер детали или пункта, а не название раздела
MIN_HEADING_LETTERS = 3
# Оглавление из 1–2 пунктов — закладки с именем файла, а не разделы руководства
MIN_TOC_ENTRIES = 3
# Закладка «Page 32», «Страница 12» или «51-100» — номер или диапазон страниц, а не раздел
_PAGE_BOOKMARK = re.compile(r"^((page|страница|стр\.?)\s*\d+|\d+\s*[-–]\s*\d+)$", re.IGNORECASE)


def _from_toc(toc: list[list], page_count: int) -> dict[int, str]:
    sections, current = {}, ""
    entries = sorted(((int(page), title.strip()) for _, title, page in toc if page > 0))
    index = 0
    for number in range(1, page_count + 1):
        while index < len(entries) and entries[index][0] <= number:
            current = entries[index][1]
            index += 1
        sections[number] = current
    return sections


def _body_size(pages: list[Page]) -> float | None:
    weight: Counter[float] = Counter()
    for page in pages:
        for block in page.blocks:
            weight[round(block.font_size, 1)] += len(block.text)
    return weight.most_common(1)[0][0] if weight else None


def _from_headings(pages: list[Page]) -> dict[int, str]:
    body = _body_size(pages)
    sections, current = {}, ""
    for page in pages:
        for block in page.blocks:
            is_heading = (
                body is not None
                and block.font_size >= body * HEADING_SIZE_RATIO
                and len(block.text.split()) <= HEADING_MAX_WORDS
                and sum(c.isalpha() for c in block.text) >= MIN_HEADING_LETTERS
            )
            if is_heading:
                current = " ".join(block.text.split())
        sections[page.number] = current
    return sections


def resolve_sections(path: Path, pages: list[Page]) -> dict[int, str]:
    """Раздел страницы: из оглавления PDF, иначе из ближайшего заголовка, иначе пустой.

    Раздел — последний заголовок до конца страницы включительно.
    """
    with pymupdf.open(path) as pdf:
        toc = [
            entry
            for entry in pdf.get_toc()
            if entry[1].strip() and not _PAGE_BOOKMARK.match(entry[1].strip())
        ]
    if len(toc) >= MIN_TOC_ENTRIES:
        return _from_toc(toc, len(pages))
    return _from_headings(pages)
