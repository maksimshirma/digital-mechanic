import numpy as np

from app.rag.store import NumpyBm25Store
from app.rag.types import Chunk, Figure


def _chunk(doc: str, page: int, text: str) -> Chunk:
    return Chunk(text, doc, page, "sec", ("M",))


def _doc(doc: str, texts: list[str], axis: int):
    chunks = [_chunk(doc, i + 1, t) for i, t in enumerate(texts)]
    vectors = np.zeros((len(texts), 3), dtype=np.float32)
    vectors[:, axis] = 1.0
    return chunks, vectors


def _store(tmp_path):
    store = NumpyBm25Store(tmp_path / "index")
    store.add_document(*_doc("a", ["момент затяжки болтов головки", "заливка масла"], 0))
    store.add_document(*_doc("b", ["регулировка клапанов", "затяжка гаек"], 1))
    return store


def test_add_and_remove_document_keeps_others(tmp_path):
    store = _store(tmp_path)
    store.remove_document("a")
    assert not store.has_document("a") and store.has_document("b")
    hits = store.search_words("клапанов", 5)
    assert [h.chunk.document_id for h in hits] == ["b"]
    assert store.search_words("масла", 5) == []


def test_word_search_uses_stemming(tmp_path):
    hits = _store(tmp_path).search_words("затяжка болта", 5)
    assert hits[0].chunk.text == "момент затяжки болтов головки"


def test_vector_search_ranks_by_similarity(tmp_path):
    hits = _store(tmp_path).search_vectors(np.array([0, 1, 0], dtype=np.float32), 2)
    assert {h.chunk.document_id for h in hits} == {"b"}


def test_archived_document_is_hidden_but_stays_in_index(tmp_path):
    store = _store(tmp_path)
    store.set_archived("a", True)
    assert store.has_document("a")
    assert store.search_words("масла", 5) == []
    assert all(h.chunk.document_id == "b" for h in store.search_vectors(np.ones(3), 10))
    store.set_archived("a", False)
    assert store.search_words("масла", 5)


def test_document_filter(tmp_path):
    store = _store(tmp_path)
    hits = store.search_words("затяжка", 5, document_ids={"b"})
    assert {h.chunk.document_id for h in hits} == {"b"}


def test_index_survives_restart(tmp_path):
    store = _store(tmp_path)
    store.set_archived("b", True)
    figure = Figure(1, tmp_path / "f.png", "Рис. 1 Насос", "Рис. 1 Насос", "Смазка", "Док. Смазка.")
    store.add_document(
        [_chunk("c", 1, "насос")],
        np.array([[0, 0, 1]], dtype=np.float32),
        figures=[figure],
        figure_vectors=np.array([[0, 1, 0]], dtype=np.float32),
    )
    reloaded = NumpyBm25Store(tmp_path / "index")
    assert reloaded.has_document("a") and reloaded.has_document("c")
    assert reloaded.search_words("клапанов", 5) == []  # архив сохранился
    (hit,) = reloaded.search_words("насос", 5)
    assert hit.chunk.text == "насос"
    assert reloaded.figures({"c"}) == [("c", figure)]  # рисунок и его описание сохранились


def test_empty_store_returns_nothing(tmp_path):
    store = NumpyBm25Store(tmp_path / "index")
    assert store.search_words("x", 3) == [] and store.search_vectors(np.ones(3), 3) == []
