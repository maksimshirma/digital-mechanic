from app.rag.parsing import parse_pdf
from tests.pdf_fixtures import make_figure_pdf


def test_parse_pdf_returns_chunks_with_figures(tmp_path):
    path = make_figure_pdf(tmp_path / "a.pdf", [(200, "Fig. 1 Block")], text="engine block")
    chunks = parse_pdf(path, "doc", ("M1", "M2"), tmp_path / "fig")
    assert len(chunks) == 1
    assert chunks[0].engine_models == ("M1", "M2")
    assert chunks[0].figures[0].path.exists()
