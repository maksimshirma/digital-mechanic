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
