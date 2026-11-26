from app.rag.chunking import chunk_pages
from app.rag.figures import attach_figures, extract_figures
from app.rag.pages import read_pages
from tests.pdf_fixtures import make_figure_pdf


def test_small_image_is_skipped_and_large_is_cut(tmp_path):
    path = make_figure_pdf(tmp_path / "a.pdf", [(50, None), (200, None)])
    figures = extract_figures(path, tmp_path / "fig")
    assert [f.path.exists() for f in figures[1]] == [True]
    assert len(figures[1]) == 1


def test_caption_next_to_figure_is_attached(tmp_path):
    path = make_figure_pdf(tmp_path / "a.pdf", [(200, "Fig. 3 Cylinder head")])
    (figure,) = extract_figures(path, tmp_path / "fig")[1]
    assert figure.caption == "Fig. 3 Cylinder head"


def test_figure_without_caption_is_kept(tmp_path):
    path = make_figure_pdf(tmp_path / "a.pdf", [(200, None)])
    (figure,) = extract_figures(path, tmp_path / "fig")[1]
    assert figure.caption is None
    assert figure.page == 1


def test_chunk_returns_figures_of_its_page(tmp_path):
    path = make_figure_pdf(tmp_path / "a.pdf", [(200, "Fig. 1 Block")])
    chunks = chunk_pages(read_pages(path), "d", ("M",))
    chunks = attach_figures(chunks, extract_figures(path, tmp_path / "fig"))
    assert all(len(c.figures) == 1 and c.figures[0].caption for c in chunks)
