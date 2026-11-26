import dataclasses

import pytest

from app.rag.pages import NoTextLayerError, read_pages
from app.rag.types import Chunk
from tests.pdf_fixtures import make_pdf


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
    assert names == {"text", "document_id", "page", "section", "engine_models", "figures"}
