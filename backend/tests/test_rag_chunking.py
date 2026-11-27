from app.rag.chunking import chunk_pages
from app.rag.pages import read_pages
from tests.pdf_fixtures import make_pdf, make_table_pdf

MODELS = ("YAMZ-236M2",)


def _words(prefix: str, n: int) -> str:
    return " ".join(f"{prefix}{i}" for i in range(n))


def test_chunk_never_crosses_page(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [_words("a", 40), _words("b", 40)])
    chunks = chunk_pages(read_pages(path), "doc", MODELS)
    assert [c.page for c in chunks] == [1, 2]
    assert "b0" not in chunks[0].text and "a0" not in chunks[1].text


def test_long_text_is_cut_into_150_words_with_30_overlap(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [_words("w", 700)])
    pages = read_pages(path)
    # insert_textbox режет по ширине; слов на странице должно остаться ровно 700
    assert len(pages[0].text.split()) == 700
    chunks = chunk_pages(pages, "doc", MODELS)
    sizes = [len(c.text.split()) for c in chunks]
    assert sizes == [150, 150, 150, 150, 150, 100]
    first, second = chunks[0].text.split(), chunks[1].text.split()
    assert first[-30:] == second[:30]


def test_table_is_a_single_chunk_without_duplicate_in_text(tmp_path):
    rows = [["Part", "Torque"], ["Head bolt", "120 Nm"], ["Flywheel", "180 Nm"]]
    path = make_table_pdf(tmp_path / "a.pdf", rows)
    chunks = chunk_pages(read_pages(path), "doc", MODELS)
    tables = [c for c in chunks if "Head bolt" in c.text]
    assert len(tables) == 1
    assert "Flywheel" in tables[0].text and "180 Nm" in tables[0].text
    assert sum("Head bolt" in c.text for c in chunks) == 1


def test_chunk_knows_document_page_and_engine_models(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["x y z"])
    (chunk,) = chunk_pages(read_pages(path), "ymz-236", MODELS)
    assert (chunk.document_id, chunk.page, chunk.engine_models) == ("ymz-236", 1, MODELS)
