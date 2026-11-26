from pathlib import Path

import pymupdf


def make_pdf(path: Path, pages: list[str], *, header: str | None = None, footer: bool = False):
    """Мини-PDF: на странице `body`, сверху `header`, снизу «Page N».

    Латиница: встроенные шрифты PyMuPDF не знают кириллицу.
    """
    pdf = pymupdf.open()
    for number, body in enumerate(pages, start=1):
        page = pdf.new_page()
        if header:
            page.insert_text((72, 40), header, fontsize=9)
        words = body.split()
        for row, start in enumerate(range(0, len(words), 10)):
            page.insert_text((72, 100 + row * 7), " ".join(words[start : start + 10]), fontsize=6)
        if footer:
            page.insert_text((280, 820), f"Page {number}", fontsize=9)
    pdf.save(path)
    pdf.close()
    return path


def make_table_pdf(path: Path, rows: list[list[str]], *, intro: str = "Intro text"):
    """PDF с одной страницей: абзац и таблица с линиями (её находит `find_tables`)."""
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_textbox(pymupdf.Rect(72, 60, 520, 120), intro, fontsize=11)
    x0, y0, cw, rh = 72, 200, 150, 30
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            rect = pymupdf.Rect(x0 + c * cw, y0 + r * rh, x0 + (c + 1) * cw, y0 + (r + 1) * rh)
            page.draw_rect(rect, width=0.8)
            page.insert_textbox(rect + (4, 6, -4, -2), cell, fontsize=10)
    pdf.save(path)
    pdf.close()
    return path


def make_headed_pdf(path: Path, pages: list[tuple[str | None, str]], *, toc: list | None = None):
    """Страницы «заголовок крупным шрифтом + абзац»; `toc` — оглавление [[уровень, имя, стр]]."""
    pdf = pymupdf.open()
    for heading, body in pages:
        page = pdf.new_page()
        if heading:
            page.insert_text((72, 80), heading, fontsize=18)
        for row, start in enumerate(range(0, len(body.split()), 10)):
            line = " ".join(body.split()[start : start + 10])
            page.insert_text((72, 120 + row * 14), line, fontsize=10)
    if toc:
        pdf.set_toc(toc)
    pdf.save(path)
    pdf.close()
    return path


def make_figure_pdf(path: Path, figures: list[tuple[int, str | None]], text: str = "page text"):
    """Одна страница с текстом и растровыми квадратами `(сторона, подпись | None)`."""
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 60), text, fontsize=11)
    y = 100.0
    for side, caption in figures:
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, side, side), False)
        pixmap.set_rect(pixmap.irect, (30 + side % 200, 90, 160))
        page.insert_image(pymupdf.Rect(72, y, 72 + side, y + side), pixmap=pixmap)
        if caption:
            page.insert_text((72, y + side + 14), caption, fontsize=10)
        y += side + 40
    pdf.save(path)
    pdf.close()
    return path
