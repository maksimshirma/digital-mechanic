import dataclasses

import pymupdf
import pytest

from app.rag.pages import NoTextLayerError, _is_frame, read_pages
from app.rag.types import Chunk
from tests.pdf_fixtures import make_pdf, make_table_pdf


def test_running_header_and_page_number_are_dropped(tmp_path):
    path = make_pdf(
        tmp_path / "a.pdf",
        ["First page", "Second page", "Third page"],
        header="YAMZ-236 Manual",
        footer=True,
    )
    pages = read_pages(path)
    assert [p.number for p in pages] == [1, 2, 3]
    for page in pages:
        assert "YAMZ-236" not in page.text
        assert "Page " not in page.text
    assert "Second page" in pages[1].text


def test_page_without_text_layer_is_kept_empty(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["Has text", "", "Text again"])
    pages = read_pages(path)
    assert len(pages) == 3
    assert pages[1].text == ""


def test_pdf_without_any_text_fails(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["", ""])
    with pytest.raises(NoTextLayerError, match="нет текстового слоя"):
        read_pages(path)


def test_chunk_fields():
    names = {f.name for f in dataclasses.fields(Chunk)}
    assert names == {
        "text",
        "document_id",
        "page",
        "section",
        "engine_models",
        "figures",
        "is_table",
        "context",
    }


def test_tables_survive_running_block_removal_on_a_long_document(tmp_path):
    import pymupdf

    rows = [["Part", "Torque"], ["Head bolt", "120 Nm"]]
    source = make_table_pdf(tmp_path / "one.pdf", rows)
    pdf = pymupdf.open()
    for _ in range(4):  # меньше трёх страниц колонтитулы не снимаются: нужно больше
        pdf.insert_pdf(pymupdf.open(source))
    pdf.save(tmp_path / "many.pdf")

    pages = read_pages(tmp_path / "many.pdf")

    assert len(pages) == 4 and all(page.tables for page in pages)
    assert pages[0].tables[0].rows[1] == ["Head bolt", "120 Nm"]


def test_frame_is_not_a_table():
    page = pymupdf.Rect(0, 0, 595, 842)

    assert _is_frame((30, 30, 565, 812), page, cells=12)  # почти весь лист
    assert _is_frame((100, 100, 300, 200), page, cells=2)  # 1–2 ячейки
    assert not _is_frame((72, 200, 522, 260), page, cells=4)  # обычная таблица


def test_text_of_a_frame_table_stays_in_the_page_text(tmp_path, monkeypatch):
    rows = [["Part", "Torque"], ["Head bolt", "120 Nm"]]
    path = make_table_pdf(tmp_path / "t.pdf", rows)
    assert read_pages(path)[0].tables  # обычная таблица остаётся таблицей

    monkeypatch.setattr("app.rag.pages._is_frame", lambda *args: True)
    page = read_pages(path)[0]

    assert page.tables == [] and "120 Nm" in page.text


def _rotated_pdf(path, *, x: float):
    pdf = pymupdf.open()
    for number in range(4):
        page = pdf.new_page()
        page.insert_text((72, 300), f"Body text of page {number} with 120 Nm", fontsize=10)
        page.insert_text((x, 700), f"STAMP {number}", fontsize=10, rotate=90)
    pdf.save(path)
    pdf.close()
    return path


def test_rotated_stamp_at_the_page_edge_is_dropped(tmp_path):
    pages = read_pages(_rotated_pdf(tmp_path / "stamp.pdf", x=40))

    assert all("STAMP" not in page.text and "120 Nm" in page.text for page in pages)


def test_rotated_text_inside_the_page_is_kept(tmp_path):
    pages = read_pages(_rotated_pdf(tmp_path / "inner.pdf", x=300))

    assert all("STAMP" in page.text for page in pages)


def test_value_list_is_reassembled_from_wrapped_label_lines(tmp_path):
    from tests.pdf_fixtures import make_value_list_pdf

    rows = [
        ("Hub nut of the", "water pump pulley", "100-140"),
        ("Studs nuts of the", "pulley flank", "18-25"),
        ("Clutch housing bolts", "to flywheel housing", "98-108"),
    ]
    path = make_value_list_pdf(tmp_path / "list.pdf", rows)

    [table] = read_pages(path)[0].tables

    assert table.rows == [
        ["Joint", "Torque"],
        ["Hub nut of the water pump pulley", "100-140"],
        ["Studs nuts of the pulley flank", "18-25"],
        ["Clutch housing bolts to flywheel housing", "98-108"],
    ]


def test_reflow_is_needed_for_split_labels_and_one_cell_bags_only():
    from app.rag.pages import needs_reflow

    glued = [
        ["Резьбовое соединение", "Момент"],
        ["Гайка крепления ступицы", ""],
        ["насоса\nГайки шпилек", "100-140"],
        ["водяного насоса", "18-25"],
    ]
    bag = [["Joint", "Torque"], ["a\nb\nc\nd\ne", "100-140\n18-25\n98-108"]]
    proper = [["Деталь", "Момент"], ["Болт", "120"], ["Гайка", "80"]]
    texts = [
        ["Причина", "Способ"],
        ["Нет масла в\nкорпусе", ""],
        ["насоса", "Долить масло в корпус муфты"],
    ]

    assert needs_reflow(glued) and needs_reflow(bag)
    assert not needs_reflow(proper)
    assert not needs_reflow(texts)  # текст в обеих колонках: строки пересобирать нельзя
    assert not needs_reflow([["a", "b", "c"], ["x", "1", ""], ["y", "2", ""]])  # не двухколонная
