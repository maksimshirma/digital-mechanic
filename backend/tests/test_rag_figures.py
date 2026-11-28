from pathlib import Path

import numpy as np

from app.rag.chunking import chunk_pages
from app.rag.figures import attach_figures, extract_figures, match_figures
from app.rag.pages import read_pages
from app.rag.store import NumpyBm25Store
from app.rag.types import Chunk, Figure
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


def _figure(name: str, caption: str | None, page: int = 1) -> Figure:
    return Figure(page, Path(f"/idx/figures/doc/{name}.png"), caption)


BELT = _figure("p0023-1", "Рис. 8. Проверка натяжения ремня", 23)
HEADS = _figure("p0020-2", "Рис. 6. Последовательность затяжки гаек головок цилиндров", 20)
PLAIN = _figure("p0021-3", None, 21)


def test_figure_is_matched_by_number():
    assert match_figures("покажи рис. 8", [HEADS, BELT, PLAIN], 3) == [BELT]


def test_figure_is_matched_by_caption_words():
    assert match_figures("рисунок натяжения ремня", [HEADS, BELT, PLAIN], 3) == [BELT]


def test_unrelated_request_matches_nothing():
    assert match_figures("схема топливного насоса", [HEADS, BELT, PLAIN], 3) == []
    assert match_figures("покажи рисунок", [HEADS, BELT], 3) == []


def test_store_lists_figures_of_chosen_documents_once(tmp_path):
    chunk = Chunk("текст", "doc", 23, "", ("M",), figures=(BELT,))
    other = Chunk("текст", "other", 1, "", ("M",), figures=(HEADS,))
    store = NumpyBm25Store(tmp_path)
    store.add_document([chunk, chunk], np.ones((2, 2)))
    store.add_document([other], np.ones((1, 2)))

    assert store.figures({"doc"}) == [("doc", BELT)]
    store.set_archived("doc", True)
    assert store.figures({"doc"}) == []
