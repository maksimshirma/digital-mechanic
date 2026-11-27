import numpy as np
import pytest

from app.rag.search import HybridManualSearch, SearchSettings
from app.rag.store import NumpyBm25Store
from app.rag.types import Chunk

AXES = {"масло": (1.0, 0.0, 0.0), "клапаны": (0.0, 1.0, 0.0), "ремень": (0.0, 0.0, 1.0)}


class FakeEmbedder:
    """Вектор текста — ось слова из AXES; без слова — вектор, далёкий от всех осей."""

    def embed_passages(self, texts):
        return np.array([self._axis(t) for t in texts], dtype=np.float32)

    def embed_queries(self, texts):
        return self.embed_passages(texts)

    @staticmethod
    def _axis(text):
        for word, axis in AXES.items():
            if word in text:
                return axis
        return (0.577, 0.577, 0.577)


class FakeDocuments:
    def __init__(self, by_engine: dict[str, dict[str, str]]) -> None:
        self.by_engine = by_engine

    def searchable_documents(self, engine_model):
        return self.by_engine.get(engine_model, {})


def _add(store, embedder, doc, engines, pages):
    chunks = [Chunk(text, doc, page, "", engines) for page, text in pages]
    store.add_document(chunks, embedder.embed_passages([c.text for c in chunks]))


@pytest.fixture
def parts(tmp_path):
    embedder = FakeEmbedder()
    store = NumpyBm25Store(tmp_path / "index")
    _add(
        store, embedder, "y536", ("ЯМЗ-536",), [(10, "масло моторное 22 л"), (11, "клапаны зазор")]
    )
    _add(store, embedder, "y236", ("ЯМЗ-236",), [(5, "масло моторное 28 л")])
    docs = FakeDocuments({"ЯМЗ-536": {"y536": "536 РЭ"}, "ЯМЗ-236": {"y236": "236 РЭ"}})
    return store, embedder, docs


def _search(parts, threshold=0.8, k=5):
    store, embedder, docs = parts
    return HybridManualSearch(store, embedder, docs, SearchSettings(threshold, k))


def test_only_documents_of_vehicle_engine(parts):
    found = _search(parts).search("ЯМЗ-536", "масло")

    assert [(p.document, p.page) for p in found] == [("536 РЭ", 10)]


def test_archived_document_is_not_returned(parts):
    store, _, docs = parts
    store.set_archived("y536", True)
    docs.by_engine["ЯМЗ-536"] = {}

    assert _search(parts).search("ЯМЗ-536", "масло") == []


def test_archived_document_is_hidden_by_store_even_if_listed(parts):
    store, _, _ = parts
    store.set_archived("y536", True)

    assert _search(parts).search("ЯМЗ-536", "масло") == []


def test_unknown_engine_gives_empty_list(parts):
    assert _search(parts).search("ЗМЗ-1", "масло") == []


def test_at_most_k_passages_with_document_and_page(tmp_path):
    embedder = FakeEmbedder()
    store = NumpyBm25Store(tmp_path / "index")
    _add(store, embedder, "d", ("M",), [(n, f"масло страница {n}") for n in range(1, 9)])
    search = HybridManualSearch(
        store, embedder, FakeDocuments({"M": {"d": "Док"}}), SearchSettings(0.8, 5)
    )

    found = search.search("M", "масло")

    assert len(found) == 5
    assert all(p.document == "Док" and p.page >= 1 for p in found)


def test_chunk_below_threshold_is_cut_even_if_found_by_words(parts):
    # Слово «зазор» есть в тексте, но вектор запроса далёк от оси клапанов
    assert _search(parts).search("ЯМЗ-536", "зазор") == []


def test_no_match_above_threshold_gives_empty_list(parts):
    assert _search(parts).search("ЯМЗ-536", "ремень") == []


def test_chunk_found_only_by_words_is_returned_when_cosine_passes(parts):
    found = _search(parts, threshold=0.5).search("ЯМЗ-536", "зазор")

    assert found[0].page == 11


def test_word_match_ranks_first_when_both_lists_agree(parts):
    found = _search(parts, threshold=0.0).search("ЯМЗ-536", "клапаны зазор")

    assert found[0].page == 11


def _two_documents(tmp_path, counts=(2, 6)):
    """РЭ короткое, РК длинное и совпадает с запросом «ремонту» сильнее."""
    embedder = FakeEmbedder()
    store = NumpyBm25Store(tmp_path / "index")
    for (doc, label), count in zip(
        (("re", "эксплуатации"), ("rk", "ремонту")), counts, strict=True
    ):
        _add(
            store,
            embedder,
            doc,
            ("M",),
            [(n, f"масло {label} страница {n}") for n in range(1, count + 1)],
        )
    docs = FakeDocuments({"M": {"re": "М РЭ", "rk": "М РК"}})
    return store, embedder, docs


def _quota_search(parts, **settings):
    store, embedder, docs = parts
    return HybridManualSearch(store, embedder, docs, SearchSettings(0.8, 5, **settings))


def test_document_argument_narrows_the_search_to_that_document(tmp_path):
    search = _quota_search(_two_documents(tmp_path))

    found = search.search("M", "масло", "М РК")

    assert {p.document for p in found} == {"М РК"} and len(found) == 5
    assert search.search("M", "масло", "Чужой документ") == []


def test_quota_keeps_one_document_from_taking_the_whole_top(tmp_path):
    search = _quota_search(_two_documents(tmp_path), max_per_document=3)

    found = search.search("M", "масло ремонту")

    per_document = [p.document for p in found]
    assert len(found) == 5 and per_document.count("М РК") == 3 and per_document.count("М РЭ") == 2


def test_quota_does_not_apply_when_the_other_document_has_nothing_above_the_threshold(tmp_path):
    store, embedder, docs = _two_documents(tmp_path)
    store.remove_document("re")
    _add(store, embedder, "re", ("M",), [(1, "зазор клапанов")])  # вектор далёк от запроса
    search = _quota_search((store, embedder, docs), max_per_document=3)

    found = search.search("M", "масло")

    assert {p.document for p in found} == {"М РК"} and len(found) == 5


def test_documents_lists_titles_of_the_engine(tmp_path):
    search = _quota_search(_two_documents(tmp_path))

    assert search.documents("M") == ["М РК", "М РЭ"] and search.documents("Z") == []


class FakeReranker:
    """Оценка — число «ремонту» в тексте: перебивает порядок RRF."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def score(self, query, texts):
        self.calls.append((query, len(texts)))
        return [float(t.count("страница 4")) for t in texts]


def test_reranker_reorders_the_candidates_above_the_threshold(tmp_path):
    store, embedder, docs = _two_documents(tmp_path, counts=(2, 6))
    reranker = FakeReranker()
    search = HybridManualSearch(store, embedder, docs, SearchSettings(0.8, 3), reranker=reranker)

    found = search.search("M", "масло ремонту", "М РК")

    assert found[0].page == 4 and reranker.calls == [("масло ремонту", 6)]


def test_without_a_reranker_the_order_is_the_rrf_order(tmp_path):
    store, embedder, docs = _two_documents(tmp_path, counts=(2, 6))

    found = HybridManualSearch(store, embedder, docs, SearchSettings(0.8, 3)).search(
        "M", "масло ремонту", "М РК"
    )

    assert found[0].page == 1


def test_reranker_does_not_run_when_nothing_passed_the_threshold(tmp_path):
    store, embedder, docs = _two_documents(tmp_path)
    reranker = FakeReranker()
    search = HybridManualSearch(store, embedder, docs, SearchSettings(0.999), reranker=reranker)

    assert search.search("M", "ремень") == [] and reranker.calls == []
