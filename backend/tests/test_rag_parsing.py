from app.rag.parsing import parse_document, parse_pdf
from tests.pdf_fixtures import make_figure_pdf


def test_parse_document_returns_chunks_and_figures_separately(tmp_path):
    path = make_figure_pdf(tmp_path / "a.pdf", [(200, "Fig. 1 Block")], text="engine block")

    parsed = parse_document(path, "doc", ("M1", "M2"), tmp_path / "fig")

    (chunk,) = parsed.chunks
    (figure,) = parsed.figures
    assert chunk.engine_models == ("M1", "M2")
    assert figure.path.exists() and figure.caption == "Fig. 1 Block"
    assert figure.description == "Fig. 1 Block" and figure.page == 1


def test_parse_pdf_returns_only_chunks_and_still_cuts_the_figures(tmp_path):
    path = make_figure_pdf(tmp_path / "a.pdf", [(200, "Fig. 1 Block")], text="engine block")

    chunks = parse_pdf(path, "doc", ("M1",), tmp_path / "fig")

    assert len(chunks) == 1 and list((tmp_path / "fig").glob("*.png"))
