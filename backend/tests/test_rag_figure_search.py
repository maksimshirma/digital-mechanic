import numpy as np
import pymupdf
import pytest

from app.agent.search import FigureRef
from app.rag.figures import caption_number, query_number, query_words, rank_numbered
from app.rag.search import HybridManualSearch, SearchSettings
from app.rag.starter import DataDirs, index_pdf
from app.rag.store import NumpyBm25Store
from app.rag.types import Chunk, Figure
from tests.pdf_fixtures import make_pages_pdf, solid_pixmap

AXES = {"рем": (1.0, 0.0, 0.0), "клапан": (0.0, 1.0, 0.0), "масл": (0.0, 0.0, 1.0)}


class AxisEmbedder:
    """Вектор текста — ось по корню слова; без корня — вектор, далёкий от всех осей."""

    def embed_passages(self, texts):
        return np.array([self._axis(t) for t in texts], dtype=np.float32)

    def embed_queries(self, texts):
        return self.embed_passages(texts)

    @staticmethod
    def _axis(text):
        for stem, axis in AXES.items():
            if stem in text.casefold():
                return axis
        return (0.577, 0.577, 0.577)


class Docs:
    def __init__(self, by_engine):
        self.by_engine = by_engine

    def searchable_documents(self, engine_model):
        return self.by_engine.get(engine_model, {})


def figure(doc_dir, name, caption, description=None, page=1, context="") -> Figure:
    return Figure(page, doc_dir / f"{name}.png", caption, description or caption or "", "", context)


@pytest.fixture
def store(tmp_path):
    store = NumpyBm25Store(tmp_path / "index")
    embedder = AxisEmbedder()
    for document_id, figures in {
        "re": [
            figure(tmp_path / "re", "p0023-1", "Рис. 8. Проверка натяжения ремня", page=23),
            figure(tmp_path / "re", "p0030-1", "Рис. 6. Регулировка зазора клапанов", page=30),
            figure(tmp_path / "re", "p0041-1", None, "Заливка масла в двигатель", page=41),
        ],
        "rk": [
            figure(tmp_path / "rk", "p0099-1", "Рис. 8. Замена ремня привода", page=99),
            figure(tmp_path / "rk", "p0100-1", "Рис. 9. Снятие клапанов", page=100),
        ],
    }.items():
        store.add_document(
            [Chunk("текст", document_id, 1, "", ("M",))],
            np.ones((1, 3), dtype=np.float32),
            figures=figures,
            figure_vectors=embedder.embed_passages([f.search_text for f in figures]),
        )
    return store


def search(store, threshold=0.8, **kwargs) -> HybridManualSearch:
    docs = Docs({"M": {"re": "М РЭ", "rk": "М РК"}})
    return HybridManualSearch(store, AxisEmbedder(), docs, SearchSettings(threshold), **kwargs)


# --- хранение (T4) ---------------------------------------------------------------------------


def test_store_keeps_figures_apart_from_chunks_and_removes_them_with_the_document(store):
    assert [(owner, f.page) for owner, f in store.figures({"re", "rk"})] == [
        ("re", 23),
        ("re", 30),
        ("re", 41),
        ("rk", 99),
        ("rk", 100),
    ]
    store.remove_document("rk")

    assert [owner for owner, _ in store.figures({"re", "rk"})] == ["re", "re", "re"]
    assert store.search_figure_vectors(np.array([1.0, 0, 0]), 5)[0].document_id == "re"


def test_archived_document_hides_its_figures(store):
    store.set_archived("rk", True)

    assert {owner for owner, _ in store.figures({"re", "rk"})} == {"re"}
    hits = store.search_figure_vectors(np.array([1.0, 0, 0]), 10)
    assert {hit.document_id for hit in hits} == {"re"}
    assert {hit.document_id for hit in store.search_figure_words("ремня", 10)} == {"re"}


def test_figures_survive_restart_with_vectors_and_descriptions(store, tmp_path):
    reloaded = NumpyBm25Store(tmp_path / "index")

    assert reloaded.figures({"re"}) == store.figures({"re"})
    best = reloaded.search_figure_vectors(np.array([0.0, 0, 1.0]), 1)[0]
    assert best.figure.description == "Заливка масла в двигатель"
    assert best.figure.caption is None


def test_figure_vectors_must_match_figures(tmp_path):
    store = NumpyBm25Store(tmp_path)

    with pytest.raises(ValueError, match="рисунков"):
        store.add_document(
            [Chunk("текст", "d", 1, "", ("M",))],
            np.ones((1, 3)),
            figures=[figure(tmp_path, "p0001-1", "Рис. 1 А")],
            figure_vectors=None,
        )


def test_document_without_figures_keeps_other_figures(store):
    store.add_document([Chunk("текст", "plain", 1, "", ("M",))], np.ones((1, 3)))
    store.remove_document("plain")

    assert len(store.figures({"re", "rk", "plain"})) == 5


def test_words_search_over_figure_descriptions_uses_stems(store):
    hits = store.search_figure_words("натяжение ремня", 5)

    assert hits[0].figure.caption == "Рис. 8. Проверка натяжения ремня"


def test_page_without_text_keeps_its_figure_through_indexing(tmp_path):
    def draw(page, number):
        if number == 1:
            page.insert_textbox(
                pymupdf.Rect(72, 100, 520, 300), "Block of the engine and its maintenance. " * 3
            )
        else:
            page.insert_image(
                pymupdf.Rect(72, 120, 372, 320), pixmap=solid_pixmap(300, 200, (10, 90, 200))
            )

    pdf = make_pages_pdf(tmp_path / "a.pdf", 2, draw)
    dirs, index = DataDirs(tmp_path / "data"), NumpyBm25Store(tmp_path / "data" / "index")

    index_pdf(pdf, "doc", ("M",), index, AxisEmbedder(), dirs, "Manual X")

    [(owner, found)] = index.figures({"doc"})
    assert owner == "doc" and found.page == 2
    assert found.context.startswith("Manual X.")
    assert found.description.startswith("Block of the engine")  # с предыдущей страницы
    assert index.search_figure_vectors(np.ones(3, dtype=np.float32), 5)[0].figure.page == 2


# --- разбор запроса и номер (T6) ---------------------------------------------------------------


def test_query_number_and_words_drop_the_request():
    assert query_number("покажи рис. 8") == "8"
    assert query_number("рисунок 12 натяжение ремня") == "12"
    assert query_number("покажи рис. 4.13") == "4.13"
    assert query_number("рис. 8. что это") == "8"
    assert query_number("покажи схему натяжения ремня") is None
    assert query_words("покажи рисунок натяжения ремня") == ["натяжения", "ремня"]
    assert query_words("рис. 8 натяжение ремня") == ["натяжение", "ремня"]
    assert query_words("пожалуйста покажи рисунок") == []


def test_caption_number_is_read_from_the_start_of_the_caption():
    assert caption_number("Рис. 8. Проверка") == "8"
    assert caption_number("Рисунок 12") == "12"
    assert caption_number("Рис. 2.1 - Каналы системы смазки") == "2.1"
    assert caption_number("Рис.24. Поршень и шатун:") == "24"
    assert caption_number("Проверка по рис. 8") is None
    assert caption_number(None) is None


def test_numbered_figures_are_ranked_by_search_pages_then_words_then_order(tmp_path):
    records = [
        ("re", figure(tmp_path, "a", "Рис. 8. Проверка натяжения ремня", page=23)),
        ("rk", figure(tmp_path, "b", "Рис. 8. Замена ремня привода", page=99)),
        ("rk", figure(tmp_path, "c", "Рис. 8. Замена масла", page=120)),
        ("re", figure(tmp_path, "d", "Рис. 9. Другой", page=24)),
    ]
    titles = {"re": "М РЭ", "rk": "М РК"}

    plain = rank_numbered("рис. 8", records, set(), titles)
    by_page = rank_numbered("рис. 8", records, {("М РК", 120)}, titles)
    by_words = rank_numbered("рис. 8 замена ремня", records, set(), titles)
    both = rank_numbered("рис. 8 замена ремня", records, {("М РЭ", 23)}, titles)

    pages = lambda found: [f.page for _, f in found]  # noqa: E731
    assert pages(plain) == [23, 99, 120]  # порядок документа
    assert pages(by_page) == [120, 23, 99]  # страница из поиска первой
    assert pages(by_words) == [99, 23, 120]  # больше слов запроса в подписи, дальше порядок
    assert pages(both) == [23, 99, 120]  # страница из поиска важнее слов
    assert rank_numbered("натяжение ремня", records, set(), titles) == []


def test_number_returns_figures_with_that_number_first_the_searched_page(store):
    found = search(store).figures("M", "покажи рис. 8", prefer_pages={("М РК", 99)})

    assert [(f.document, f.page) for f in found] == [("М РК", 99), ("М РЭ", 23)]
    assert found[0] == FigureRef(found[0].id, "Рис. 8. Замена ремня привода", "М РК", 99)


def test_compound_number_does_not_match_its_integer_part(tmp_path):
    records = [
        ("rk", figure(tmp_path, "a", "Рис. 2.1 - Каналы смазки", page=29)),
        ("rk", figure(tmp_path, "b", "Рис. 2.2 - Каналы смазки", page=30)),
        ("re", figure(tmp_path, "c", "Рис. 2. Место смазки", page=12)),
    ]
    titles = {"re": "М РЭ", "rk": "М РК"}

    assert [f.page for _, f in rank_numbered("покажи рис. 2.1", records, set(), titles)] == [29]
    assert [f.page for _, f in rank_numbered("покажи рис. 2", records, set(), titles)] == [12]


def test_number_without_matching_caption_falls_back_to_meaning(store):
    found = search(store).figures("M", "рис. 77 натяжение ремня", None)

    assert {f.page for f in found} == {23, 99}  # по смыслу: оба про ремень


def test_number_without_matching_caption_and_without_words_gives_nothing(store):
    assert search(store).figures("M", "покажи рис. 77", None) == []


# --- поиск по смыслу (T5) ----------------------------------------------------------------------


def test_figures_are_found_by_the_meaning_of_the_description(store):
    found = search(store).figures("M", "покажи рисунок про клапаны")

    assert [(f.document, f.page) for f in found] == [("М РЭ", 30), ("М РК", 100)]


def test_figure_without_caption_is_found_and_shown_by_its_description(store):
    (found,) = search(store).figures("M", "покажи заливку масла")

    assert (found.document, found.page) == ("М РЭ", 41)
    assert found.caption == "Заливка масла в двигатель"


def test_figures_below_the_threshold_are_not_returned(store):
    # слова запроса есть в описании, но вектор запроса далёк от осей
    assert search(store, threshold=0.99).figures("M", "покажи рисунок про зазор") == []


def test_request_without_what_to_draw_gives_nothing(store):
    assert search(store).figures("M", "покажи рисунок, пожалуйста") == []


def test_document_argument_narrows_figures_to_one_manual(store):
    found = search(store).figures("M", "покажи рисунок про ремень", "М РК")

    assert {f.document for f in found} == {"М РК"}
    assert search(store).figures("M", "рис. 8", "Чужой документ") == []


def test_at_most_three_figures(tmp_path):
    store = NumpyBm25Store(tmp_path / "index")
    embedder = AxisEmbedder()
    many = [
        figure(tmp_path / "re", f"p{n:04d}-1", f"Рис. {n}. Ремень {n}", page=n) for n in range(1, 8)
    ]
    store.add_document(
        [Chunk("текст", "re", 1, "", ("M",))],
        np.ones((1, 3), dtype=np.float32),
        figures=many,
        figure_vectors=embedder.embed_passages([f.search_text for f in many]),
    )
    docs = Docs({"M": {"re": "М РЭ"}})
    subject = HybridManualSearch(store, embedder, docs, SearchSettings(0.8))

    assert len(subject.figures("M", "покажи рисунок про ремень")) == 3
    assert len(subject.figures("M", "рис. 3")) == 1


def test_archived_manual_gives_no_figures(store):
    store.set_archived("re", True)
    store.set_archived("rk", True)

    assert search(store).figures("M", "покажи рисунок про ремень") == []


def test_figures_have_their_own_threshold_defaulting_to_the_text_one(store):
    docs = Docs({"M": {"re": "М РЭ", "rk": "М РК"}})

    def make(settings):
        return HybridManualSearch(store, AxisEmbedder(), docs, settings)

    far = "покажи рисунок про зазор"  # вектор запроса далёк от осей: косинус 0.577

    assert make(SearchSettings(0.5)).figures("M", far) != []
    assert make(SearchSettings(0.5, figure_threshold=0.9)).figures("M", far) == []
    # рисунки с совпавшей осью (косинус 1.0) проходят строгий порог
    strict = make(SearchSettings(0.5, figure_threshold=0.9))
    assert [f.page for f in strict.figures("M", "покажи рисунок про клапаны")] == [30, 100]
    # общий порог 0.99 не мешает рисункам, если у них свой порог ниже
    own = make(SearchSettings(0.99, figure_threshold=0.9))
    assert own.figures("M", "покажи рисунок про клапаны") != []
    assert SearchSettings(0.8).for_figures == 0.8
    assert SearchSettings(0.8, figure_threshold=0.83).for_figures == 0.83
