import re
from dataclasses import replace
from pathlib import Path

import pymupdf

from app.rag.types import Chunk, Figure

MIN_FIGURE_SIDE = 100  # пикселей; меньше — значки и маркеры
CAPTION = re.compile(r"^(рис\.?|рисунок|fig\.?|figure)\s*\d", re.IGNORECASE)
CAPTION_REACH = 60  # пт по вертикали от рисунка до подписи


def _caption(page: pymupdf.Page, rect: pymupdf.Rect) -> str | None:
    best, best_gap = None, CAPTION_REACH + 1.0
    for x0, y0, x1, y1, text, *_ in page.get_text("blocks"):
        text = " ".join(text.split())
        if not CAPTION.match(text):
            continue
        overlaps = min(x1, rect.x1) > max(x0, rect.x0)
        gap = min(abs(y0 - rect.y1), abs(rect.y0 - y1))
        if overlaps and gap < best_gap:
            best, best_gap = text, gap
    return best


def extract_figures(path: Path, out_dir: Path) -> dict[int, list[Figure]]:
    """Вырезает встроенные изображения от 100×100 пикселей в PNG; ключ — страница по PDF."""
    out_dir.mkdir(parents=True, exist_ok=True)
    figures: dict[int, list[Figure]] = {}
    with pymupdf.open(path) as pdf:
        for number, page in enumerate(pdf, start=1):
            seen: set[int] = set()
            for info in page.get_image_info(xrefs=True):
                xref = info["xref"]
                if xref in seen or not xref:
                    continue
                if min(info["width"], info["height"]) < MIN_FIGURE_SIDE:
                    continue
                seen.add(xref)
                pixmap = pymupdf.Pixmap(pdf, xref)
                if pixmap.n - pixmap.alpha >= 4:  # CMYK -> RGB
                    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
                target = out_dir / f"p{number:04d}-{xref}.png"
                pixmap.save(target)
                caption = _caption(page, pymupdf.Rect(info["bbox"]))
                figures.setdefault(number, []).append(Figure(number, target, caption))
    return figures


def attach_figures(chunks: list[Chunk], figures: dict[int, list[Figure]]) -> list[Chunk]:
    """Каждый фрагмент получает рисунки своей страницы."""
    return [replace(c, figures=tuple(figures.get(c.page, ()))) for c in chunks]
