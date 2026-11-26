from app.rag.chunking import chunk_pages
from app.rag.pages import read_pages
from app.rag.sections import resolve_sections
from tests.pdf_fixtures import make_headed_pdf

BODY = " ".join(["body text of the page"] * 8)


def _sections(path):
    pages = read_pages(path)
    sections = resolve_sections(path, pages)
    return [(c.page, c.section) for c in chunk_pages(pages, "d", ("M",), sections)]


def test_section_comes_from_pdf_toc(tmp_path):
    path = make_headed_pdf(
        tmp_path / "a.pdf",
        [(None, BODY), (None, BODY), (None, BODY)],
        toc=[[1, "Engine", 1], [2, "Fuel", 2], [1, "Cooling", 3]],
    )
    assert _sections(path) == [(1, "Engine"), (2, "Fuel"), (3, "Cooling")]


def test_section_comes_from_heading_by_font_size_without_toc(tmp_path):
    path = make_headed_pdf(
        tmp_path / "a.pdf", [("Fuel system", BODY), (None, BODY), ("Lubrication", BODY)]
    )
    assert _sections(path) == [(1, "Fuel system"), (2, "Fuel system"), (3, "Lubrication")]


def test_section_is_empty_without_toc_and_headings(tmp_path):
    path = make_headed_pdf(tmp_path / "a.pdf", [(None, BODY), (None, BODY)])
    assert _sections(path) == [(1, ""), (2, "")]


def test_stub_toc_is_ignored_in_favour_of_headings(tmp_path):
    path = make_headed_pdf(
        tmp_path / "a.pdf",
        [("Fuel system", BODY), (None, BODY)],
        toc=[[1, "scan_2016.pdf", 1]],
    )
    assert _sections(path) == [(1, "Fuel system"), (2, "Fuel system")]
