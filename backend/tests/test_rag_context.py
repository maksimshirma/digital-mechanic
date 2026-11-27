import numpy as np

from app.agent.search import Passage
from app.rag.search import HybridManualSearch, SearchSettings
from app.rag.starter import DataDirs, chunk_context, index_pdf
from app.rag.store import NumpyBm25Store
from app.rag.types import Chunk
from tests.pdf_fixtures import make_headed_pdf


class RecordingEmbedder:
    def __init__(self) -> None:
        self.passages: list[str] = []

    def embed_passages(self, texts):
        self.passages += texts
        return np.ones((len(texts), 3), dtype=np.float32)

    def embed_queries(self, texts):
        return np.ones((len(texts), 3), dtype=np.float32)


def test_context_is_document_and_section():
    assert chunk_context("ЯМЗ-536 РК", "Моменты затяжки") == "ЯМЗ-536 РК. Моменты затяжки."
    assert chunk_context("ЯМЗ-536 РК", "") == "ЯМЗ-536 РК."
    assert chunk_context("", "Моменты затяжки") == "Моменты затяжки."
    assert chunk_context("", "") == ""


def test_search_text_has_the_context_and_the_text_stays_clean():
    chunk = Chunk("болт 120", "d", 1, "Раздел", ("M",), context="Док. Раздел.")

    assert chunk.search_text == "Док. Раздел.\nболт 120"
    assert chunk.text == "болт 120"
    assert Chunk("болт", "d", 1, "", ("M",)).search_text == "болт"


def test_index_pdf_embeds_context_and_text_and_stores_the_context(tmp_path):
    pdf = make_headed_pdf(tmp_path / "a.pdf", [("Torque table", "head bolts torque value")])
    dirs, embedder = DataDirs(tmp_path / "data"), RecordingEmbedder()
    store = NumpyBm25Store(dirs.index)

    index_pdf(pdf, "doc", ("M",), store, embedder, dirs, title="Manual X")

    [chunk] = store._chunks
    assert chunk.context.startswith("Manual X.")
    assert embedder.passages == [chunk.search_text] and "Manual X." in embedder.passages[0]
    assert NumpyBm25Store(dirs.index)._chunks[0].context == chunk.context


def test_words_search_finds_a_chunk_by_the_document_title_in_its_context(tmp_path):
    store = NumpyBm25Store(tmp_path)
    ones = np.ones((2, 3), dtype=np.float32)
    store.add_document(
        [
            Chunk("затяжка болтов", "a", 1, "", ("M",), context="Руководство по ремонту."),
            Chunk("затяжка болтов", "a", 2, "", ("M",), context="Руководство по эксплуатации."),
        ],
        ones,
    )

    hits = store.search_words("ремонту затяжка", 5)

    assert hits[0].chunk.context == "Руководство по ремонту."


def test_agent_gets_the_clean_text_without_the_context(tmp_path):
    store = NumpyBm25Store(tmp_path)
    store.add_document(
        [Chunk("болт 120", "a", 7, "", ("M",), context="Док. Раздел.")],
        np.ones((1, 3), dtype=np.float32),
    )

    class Docs:
        def searchable_documents(self, engine_model):
            return {"a": "Док"}

    search = HybridManualSearch(store, RecordingEmbedder(), Docs(), SearchSettings(0.0, 5))

    assert search.search("M", "болт") == [Passage("Док", 7, "болт 120")]
