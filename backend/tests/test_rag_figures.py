from pathlib import Path

import pymupdf
import pytest

from app.rag.figures import (
    DPI,
    MIN_FIGURE_SIDE,
    _distance,
    _glue,
    _same_column,
    extract_figures,
)
from app.rag.pages import read_pages
from app.rag.sections import resolve_sections
from tests.pdf_fixtures import make_figure_pdf, make_pages_pdf, solid_pixmap

Rect = pymupdf.Rect
PAGE = Rect(0, 0, 595, 842)


def png_size(path: Path) -> tuple[int, int]:
    pixmap = pymupdf.Pixmap(str(path))
    return pixmap.width, pixmap.height


def tiles(page, x0: float, y0: float, columns: int, rows: int, side: float = 60, gap: float = 1):
    """Рисунок, нарезанный на полосы: сетка картинок с зазором `gap`, каждая своего цвета."""
    for row in range(rows):
        for column in range(columns):
            rect = Rect(
                x0 + column * (side + gap),
                y0 + row * (side + gap),
                x0 + column * (side + gap) + side,
                y0 + row * (side + gap) + side,
            )
            page.insert_image(rect, pixmap=solid_pixmap(40, 40, (column * 40, row * 40, 90)))


# --- склейка полос (T1) ---------------------------------------------------------------------


def test_glue_chains_touching_rects_and_keeps_far_ones_apart():
    items = [
        (Rect(0, 0, 50, 50), ("a",)),
        (Rect(51, 0, 100, 50), ("b",)),  # зазор 1 пт
        (Rect(101.5, 0, 150, 50), ("c",)),  # зазор 1,5 пт к предыдущему: цепочка
        (Rect(0, 60, 50, 110), ("d",)),  # зазор 10 пт
    ]

    glued = {rect.x1 for rect, _ in _glue(items)}

    assert glued == {150, 50}


def test_glue_keeps_gap_above_two_points_apart():
    items = [(Rect(0, 0, 50, 50), ("a",)), (Rect(53, 0, 100, 50), ("b",))]

    assert len(_glue(items)) == 2


def test_strips_of_one_figure_become_one_png(tmp_path):
    path = make_pages_pdf(tmp_path / "a.pdf", 1, lambda page, _: tiles(page, 80, 100, 3, 2))

    figures = extract_figures(path, tmp_path / "fig")

    (figure,) = figures[1]
    width, height = png_size(figure.path)
    assert figure.path.name == "p0001-1.png"
    # 3 × 60 + 2 пт зазора по ширине и 2 × 60 + 1 по высоте, 150 dpi
    assert width == pytest.approx(182 * DPI / 72, abs=3)
    assert height == pytest.approx(121 * DPI / 72, abs=3)


def test_far_figures_stay_separate_and_are_numbered_in_page_order(tmp_path):
    def draw(page, _):
        page.insert_image(Rect(300, 500, 500, 640), pixmap=solid_pixmap(200, 140, (200, 0, 0)))
        page.insert_image(Rect(72, 100, 272, 240), pixmap=solid_pixmap(200, 140, (0, 200, 0)))

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    first, second = extract_figures(path, tmp_path / "fig")[1]

    assert (first.path.name, second.path.name) == ("p0001-1.png", "p0001-2.png")
    assert first.id == f"{first.path.parent.name}~p0001-1"
    assert second.id == f"{second.path.parent.name}~p0001-2"


def test_standalone_small_image_is_skipped(tmp_path):
    def draw(page, _):
        page.insert_image(Rect(72, 100, 112, 140), pixmap=solid_pixmap(300, 300, (0, 0, 200)))

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    assert extract_figures(path, tmp_path / "fig") == {}


def test_small_strips_count_when_glued_into_a_big_figure(tmp_path):
    # каждая полоса 30 × 30 пт — меньше 100 px, вместе 90 × 60 пт
    path = make_pages_pdf(
        tmp_path / "a.pdf", 1, lambda page, _: tiles(page, 80, 100, 3, 2, side=30)
    )

    (figure,) = extract_figures(path, tmp_path / "fig")[1]

    assert min(png_size(figure.path)) >= MIN_FIGURE_SIDE


def test_small_image_and_large_figure_of_the_old_fixture(tmp_path):
    path = make_figure_pdf(tmp_path / "a.pdf", [(40, None), (200, None)])

    figures = extract_figures(path, tmp_path / "fig")

    assert [f.path.exists() for f in figures[1]] == [True]
    assert len(figures[1]) == 1


def test_same_logo_on_most_pages_is_not_a_figure(tmp_path):
    def draw(page, number):
        page.insert_image(Rect(450, 40, 550, 100), pixmap=solid_pixmap(200, 120, (9, 9, 9)))
        page.insert_image(
            Rect(72, 300, 272, 440), pixmap=solid_pixmap(200, 140, (number * 30, 0, 90))
        )

    path = make_pages_pdf(tmp_path / "a.pdf", 6, draw)

    figures = extract_figures(path, tmp_path / "fig")

    assert sorted(figures) == [1, 2, 3, 4, 5, 6]
    assert all(len(found) == 1 for found in figures.values())
    assert all(found[0].path.name == f"p{n:04d}-1.png" for n, found in figures.items())


# --- подпись (T2) ---------------------------------------------------------------------------


def figure_with_caption(tmp_path, caption_at, text="Fig. 3 Cylinder head", rotate=0):
    def draw(page, _):
        page.insert_image(Rect(72, 300, 272, 440), pixmap=solid_pixmap(200, 140, (0, 90, 200)))
        page.insert_text(caption_at, text, fontsize=10, rotate=rotate)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)
    return extract_figures(path, tmp_path / "fig").get(1, [])


@pytest.mark.parametrize(
    ("caption_at", "found"),
    [
        ((72, 460), True),  # 20 пт под рисунком
        ((72, 560), True),  # 120 пт под рисунком: в радиусе 150
        ((72, 640), False),  # 200 пт: дальше
        ((72, 230), True),  # над рисунком
        ((72, 160), True),  # 140 пт над рисунком
        ((72, 100), False),  # 200 пт над рисунком
    ],
)
def test_caption_is_found_within_150_points_above_and_below(tmp_path, caption_at, found):
    figures = figure_with_caption(tmp_path, caption_at)

    assert [f.caption for f in figures] == (["Fig. 3 Cylinder head"] if found else [None])


def test_caption_beside_the_figure_is_found(tmp_path):
    figures = figure_with_caption(tmp_path, (300, 370))

    assert figures[0].caption == "Fig. 3 Cylinder head"


def test_rotated_caption_is_found(tmp_path):
    figures = figure_with_caption(tmp_path, (285, 440), rotate=90)

    assert figures[0].caption == "Fig. 3 Cylinder head"


def test_caption_in_the_other_column_is_not_taken_diagonally():
    left = Rect(50, 300, 250, 440)
    below_right = Rect(330, 480, 520, 495)  # другая колонка, ниже и правее
    below_left = Rect(60, 480, 240, 495)

    assert not _same_column(left, below_right, PAGE)
    assert _same_column(left, below_left, PAGE)
    assert _distance(left, below_right, PAGE) is None
    assert _distance(left, below_left, PAGE) == 40
    wide = Rect(40, 300, 560, 440)
    assert _same_column(wide, below_right, PAGE)  # широкий рисунок — вся ширина


def test_each_caption_goes_to_the_nearest_figure_once(tmp_path):
    def draw(page, _):
        page.insert_image(Rect(72, 100, 272, 240), pixmap=solid_pixmap(200, 140, (10, 90, 200)))
        page.insert_text((72, 258), "Fig. 1 First", fontsize=10)
        page.insert_image(Rect(72, 330, 272, 470), pixmap=solid_pixmap(200, 140, (200, 90, 10)))
        page.insert_text((72, 488), "Fig. 2 Second", fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    first, second = extract_figures(path, tmp_path / "fig")[1]

    assert (first.caption, second.caption) == ("Fig. 1 First", "Fig. 2 Second")


def test_parts_of_one_figure_share_its_caption(tmp_path):
    def draw(page, _):
        page.insert_image(Rect(72, 100, 272, 200), pixmap=solid_pixmap(200, 100, (10, 90, 200)))
        page.insert_image(Rect(72, 206, 272, 306), pixmap=solid_pixmap(200, 100, (200, 90, 10)))
        page.insert_text((72, 324), "Fig. 4 Two parts", fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    upper, lower = extract_figures(path, tmp_path / "fig")[1]

    assert upper.caption == lower.caption == "Fig. 4 Two parts"


def test_caption_inside_a_table_is_a_column_header_not_a_caption(tmp_path):
    def draw(page, _):
        page.insert_image(Rect(72, 100, 272, 240), pixmap=solid_pixmap(200, 140, (10, 90, 200)))
        for row in range(2):
            for column in range(2):
                cell = Rect(72 + column * 150, 262 + row * 24, 222 + column * 150, 286 + row * 24)
                page.draw_rect(cell, width=0.8)
                text = "Pos on fig. 2" if (row, column) == (0, 0) else "x"
                page.insert_textbox(cell + (3, 3, -3, 0), text, fontsize=9)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    (figure,) = extract_figures(path, tmp_path / "fig")[1]

    assert figure.caption is None


# --- векторные рисунки (T3) -------------------------------------------------------------------


def vector_figure(page, x0=100, y0=100, x1=360, y1=300):
    page.draw_rect(Rect(x0, y0, x1, y1), width=1)
    page.draw_line((x0, y0), (x1, y1), width=1)
    page.draw_line((x0, y1), (x1, y0), width=1)
    page.draw_circle(((x0 + x1) / 2, (y0 + y1) / 2), 40, width=1)


def test_vector_figure_is_rendered_by_its_caption(tmp_path):
    def draw(page, _):
        vector_figure(page)
        page.insert_text((100, 320), "Fig. 26. Test plug", fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    (figure,) = extract_figures(path, tmp_path / "fig")[1]

    assert figure.caption == "Fig. 26. Test plug"
    width, height = png_size(figure.path)
    # область 260 × 200 пт и поля 6 пт, 150 dpi
    assert width == pytest.approx((260 + 12) * DPI / 72, abs=4)
    assert height == pytest.approx((200 + 12) * DPI / 72, abs=4)


def test_vector_figure_beside_the_caption_is_found(tmp_path):
    def draw(page, _):
        vector_figure(page, 60, 100, 260, 300)
        page.insert_text((280, 200), "Fig. 5. Side", fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    (figure,) = extract_figures(path, tmp_path / "fig")[1]

    assert figure.caption == "Fig. 5. Side"


def test_page_frame_is_not_a_figure_and_does_not_swallow_the_figure(tmp_path):
    def draw(page, _):
        page.draw_rect(Rect(30, 30, 565, 812), width=1)  # рамка листа
        vector_figure(page)
        page.insert_text((100, 320), "Fig. 8. In frame", fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    (figure,) = extract_figures(path, tmp_path / "fig")[1]

    assert figure.caption == "Fig. 8. In frame"
    assert png_size(figure.path)[0] < 700  # рамка листа дала бы 1100 px


def test_small_drawing_under_five_percent_of_the_page_is_not_a_figure(tmp_path):
    def draw(page, _):
        vector_figure(page, 100, 100, 180, 160)  # 80 × 60 пт — меньше 5% листа
        page.insert_text((100, 180), "Fig. 9. Tiny", fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    assert extract_figures(path, tmp_path / "fig") == {}


def test_table_lines_are_not_a_vector_figure(tmp_path):
    def draw(page, _):
        for row in range(5):
            for column in range(4):
                cell = Rect(72 + column * 100, 100 + row * 40, 172 + column * 100, 140 + row * 40)
                page.draw_rect(cell, width=0.8)
                page.insert_textbox(cell + (3, 3, -3, 0), f"v{row}{column}", fontsize=9)
        page.insert_text((72, 330), "Fig. 10. Not a figure", fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    assert extract_figures(path, tmp_path / "fig") == {}


def test_vector_figure_is_skipped_without_a_caption(tmp_path):
    path = make_pages_pdf(tmp_path / "a.pdf", 1, lambda page, _: vector_figure(page))

    assert extract_figures(path, tmp_path / "fig") == {}


# --- описание (T2) --------------------------------------------------------------------------


def test_caption_is_the_description(tmp_path):
    (figure,) = figure_with_caption(tmp_path, (72, 460))

    assert figure.description == "Fig. 3 Cylinder head"


def test_description_without_caption_is_heading_and_text_below(tmp_path):
    def draw(page, _):
        page.insert_text((72, 70), "Removing the belt", fontsize=16)
        page.insert_image(Rect(72, 120, 372, 320), pixmap=solid_pixmap(300, 200, (10, 90, 200)))
        page.insert_text(
            (72, 340), "4 Remove the idler pulley and unscrew bolt 7 with key.", fontsize=10
        )

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)
    pages = read_pages(path)

    (figure,) = extract_figures(path, tmp_path / "fig", pages, resolve_sections(path, pages))[1]

    assert figure.caption is None
    assert figure.description.startswith("Removing the belt. 4 Remove the idler pulley")


def test_description_without_pages_is_the_text_below_only(tmp_path):
    def draw(page, _):
        page.insert_image(Rect(72, 120, 372, 320), pixmap=solid_pixmap(300, 200, (10, 90, 200)))
        page.insert_text((72, 340), "Check the belt tension by hand.", fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    (figure,) = extract_figures(path, tmp_path / "fig")[1]

    assert figure.description == "Check the belt tension by hand."


def test_description_is_limited_to_forty_words(tmp_path):
    long_text = " ".join(f"word{i}" for i in range(80))

    def draw(page, _):
        page.insert_image(Rect(72, 120, 372, 320), pixmap=solid_pixmap(300, 200, (10, 90, 200)))
        page.insert_textbox(Rect(72, 330, 520, 480), long_text, fontsize=10)

    path = make_pages_pdf(tmp_path / "a.pdf", 1, draw)

    (figure,) = extract_figures(path, tmp_path / "fig")[1]

    assert len(figure.description.split()) == 40


def test_picture_page_takes_the_description_from_the_previous_page(tmp_path):
    def draw(page, number):
        if number == 1:
            page.insert_textbox(
                Rect(72, 100, 520, 300),
                "Defect card block of cylinders. Figure on the next sheet. " * 3,
                fontsize=10,
            )
        else:
            page.insert_image(Rect(72, 120, 372, 320), pixmap=solid_pixmap(300, 200, (10, 90, 200)))

    path = make_pages_pdf(tmp_path / "a.pdf", 2, draw)
    pages = read_pages(path)

    (figure,) = extract_figures(path, tmp_path / "fig", pages, resolve_sections(path, pages))[2]

    assert figure.description.startswith("Defect card block of cylinders")


def test_picture_page_without_text_before_it_has_an_empty_description(tmp_path):
    path = make_pages_pdf(
        tmp_path / "a.pdf",
        1,
        lambda page, _: page.insert_image(
            Rect(72, 120, 372, 320), pixmap=solid_pixmap(300, 200, (10, 90, 200))
        ),
    )
    pages = read_pages_or_empty(path)

    (figure,) = extract_figures(path, tmp_path / "fig", pages, {})[1]

    assert figure.description == ""


def read_pages_or_empty(path):
    try:
        return read_pages(path)
    except Exception:  # PDF без текстового слоя разбор отклоняет: описание строится без страниц
        return []
