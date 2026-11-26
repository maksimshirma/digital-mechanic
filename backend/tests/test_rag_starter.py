import numpy as np

from app.config.manuals import ManualsConfig
from app.rag.starter import DataDirs, build_starter_index, starter_document_id
from app.rag.store import NumpyBm25Store
from tests.pdf_fixtures import make_pdf


class FakeEmbedder:
    def __init__(self) -> None:
        self.calls = 0

    def embed_passages(self, texts):
        self.calls += 1
        return np.ones((len(texts), 3), dtype=np.float32)

    def embed_queries(self, texts):
        return np.ones((len(texts), 3), dtype=np.float32)


def _setup(tmp_path, names=("a.pdf", "b.pdf")):
    source = tmp_path / "source"
    source.mkdir()
    for name in names:
        make_pdf(source / name, [f"manual {name} text about pumps"])
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": n, "title": n, "engine_models": ["M1"]} for n in ("a.pdf", "b.pdf")]}
    )
    dirs = DataDirs(tmp_path / "data")
    return manuals, source, NumpyBm25Store(dirs.index), dirs


def test_first_run_indexes_every_starter_manual(tmp_path):
    manuals, source, store, dirs = _setup(tmp_path)
    built = build_starter_index(manuals, source, store, FakeEmbedder(), dirs)
    assert sorted(built) == sorted(starter_document_id(n) for n in ("a.pdf", "b.pdf"))
    assert (dirs.manuals / "a.pdf").is_file()
    assert all(store.has_document(d) for d in built)
    assert {h.chunk.page for h in store.search_words("pumps", 5)} == {1}


def test_second_run_rebuilds_nothing(tmp_path):
    manuals, source, store, dirs = _setup(tmp_path)
    build_starter_index(manuals, source, store, FakeEmbedder(), dirs)
    embedder = FakeEmbedder()
    assert build_starter_index(manuals, source, store, embedder, dirs) == []
    assert embedder.calls == 0


def test_missing_document_is_built_on_next_start(tmp_path):
    manuals, source, store, dirs = _setup(tmp_path)
    build_starter_index(manuals, source, store, FakeEmbedder(), dirs)
    store.remove_document(starter_document_id("b.pdf"))
    built = build_starter_index(manuals, source, store, FakeEmbedder(), dirs)
    assert built == [starter_document_id("b.pdf")]


def test_missing_source_file_is_skipped_not_fatal(tmp_path):
    manuals, source, store, dirs = _setup(tmp_path)
    (source / "b.pdf").unlink()
    built = build_starter_index(manuals, source, store, FakeEmbedder(), dirs)
    assert built == [starter_document_id("a.pdf")]
