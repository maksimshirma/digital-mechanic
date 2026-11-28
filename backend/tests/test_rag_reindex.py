import io

import numpy as np

from app.config.manuals import ManualsConfig
from app.db.models import Document, DocumentStatus
from app.rag import starter as starter_module
from app.rag.parsing import PARSE_VERSION
from app.rag.starter import DataDirs, build_starter_index, starter_document_id
from app.rag.store import NumpyBm25Store
from app.rag.types import Chunk
from tests.library_fixtures import FakeEmbedder, make_library
from tests.pdf_fixtures import make_pdf


def _chunk(doc: str) -> Chunk:
    return Chunk("text", doc, 1, "", ("M",))


def test_store_keeps_the_parse_version_per_document(tmp_path):
    store = NumpyBm25Store(tmp_path)
    store.add_document([_chunk("a")], np.ones((1, 3), dtype=np.float32), version=2)
    store.add_document([_chunk("b")], np.ones((1, 3), dtype=np.float32))

    reopened = NumpyBm25Store(tmp_path)

    assert (reopened.document_version("a"), reopened.document_version("b")) == (2, 0)
    reopened.remove_document("a")
    assert reopened.document_version("a") == 0


def test_old_index_without_versions_counts_as_version_zero(tmp_path):
    import json

    store = NumpyBm25Store(tmp_path)
    store.add_document([_chunk("a")], np.ones((1, 3), dtype=np.float32), version=2)
    path = tmp_path / "chunks.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["versions"]
    path.write_text(json.dumps(data), encoding="utf-8")

    assert NumpyBm25Store(tmp_path).document_version("a") == 0


def _manifest(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    make_pdf(source / "a.pdf", ["torque bolts head"])
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": "a.pdf", "title": "A", "engine_models": ["M"]}]}
    )
    return manuals, source


def test_starter_index_is_rebuilt_when_the_parse_version_changes(tmp_path, monkeypatch):
    manuals, source = _manifest(tmp_path)
    dirs = DataDirs(tmp_path / "data")
    store = NumpyBm25Store(dirs.index)
    document_id = starter_document_id("a.pdf")

    assert build_starter_index(manuals, source, store, FakeEmbedder(), dirs) == [document_id]
    assert store.document_version(document_id) == PARSE_VERSION
    assert build_starter_index(manuals, source, store, FakeEmbedder(), dirs) == []

    monkeypatch.setattr(starter_module, "PARSE_VERSION", PARSE_VERSION + 1)
    assert build_starter_index(manuals, source, store, FakeEmbedder(), dirs) == [document_id]
    assert store.document_version(document_id) == PARSE_VERSION + 1


def test_archived_starter_document_stays_archived_after_rebuild(tmp_path, monkeypatch):
    manuals, source = _manifest(tmp_path)
    dirs = DataDirs(tmp_path / "data")
    store = NumpyBm25Store(dirs.index)
    document_id = starter_document_id("a.pdf")
    build_starter_index(manuals, source, store, FakeEmbedder(), dirs)
    store.set_archived(document_id, True)

    monkeypatch.setattr(starter_module, "PARSE_VERSION", PARSE_VERSION + 1)
    build_starter_index(manuals, source, store, FakeEmbedder(), dirs)

    assert store.is_archived(document_id)
    assert store.search_words("torque", 3) == []


def _uploaded(tmp_path, library):
    content = make_pdf(tmp_path / "u.pdf", ["torque bolts head"]).read_bytes()
    document_id = library.upload(io.BytesIO(content), "Manual U", ["ЯМЗ-236М2"])
    library.wait_idle()
    return document_id


def _outdate(store, document_id):
    chunks = [c for c in store._chunks if c.document_id == document_id]
    store._versions[document_id] = 0
    store._save()
    return chunks


def test_uploaded_document_with_old_parse_version_is_reindexed_in_background(tmp_path):
    library, store, _, factory, _ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    _outdate(store, document_id)
    assert store.document_version(document_id) == 0

    library.start_reindex()
    library.wait_idle()

    assert store.document_version(document_id) == PARSE_VERSION
    assert store.search_words("torque", 3)
    with factory() as db:
        assert db.get(Document, document_id).status == DocumentStatus.READY
    library.stop()


def test_failed_reindex_keeps_the_old_chunks(tmp_path):
    library, store, _, _, _ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    _outdate(store, document_id)
    library._embedder = FakeEmbedder(fail=RuntimeError("модель недоступна"))

    library.start_reindex()
    library.wait_idle()

    assert store.document_version(document_id) == 0 and store.search_words("torque", 3)
    library.stop()


def test_document_in_the_current_version_is_not_reindexed(tmp_path):
    library, store, _, _, _ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    library._embedder = FakeEmbedder(fail=RuntimeError("не должен вызываться"))

    library.start_reindex()
    library.wait_idle()

    assert store.document_version(document_id) == PARSE_VERSION
    library.stop()


def test_index_of_the_old_format_without_figure_files_loads_and_is_outdated(tmp_path):
    store = NumpyBm25Store(tmp_path)
    store.add_document([_chunk("a")], np.ones((1, 3), dtype=np.float32), version=PARSE_VERSION - 1)
    (tmp_path / "figures.json").unlink()
    (tmp_path / "figure_vectors.npy").unlink()

    reloaded = NumpyBm25Store(tmp_path)

    assert reloaded.has_document("a") and reloaded.figures({"a"}) == []
    assert reloaded.document_version("a") != PARSE_VERSION  # старый индекс пересоберётся


def test_figures_are_rebuilt_with_the_document(tmp_path):
    from app.rag.types import Figure

    store = NumpyBm25Store(tmp_path)
    old = Figure(1, tmp_path / "old.png", "Рис. 1 Старый", "Рис. 1 Старый")
    store.add_document(
        [_chunk("a")],
        np.ones((1, 3), dtype=np.float32),
        figures=[old],
        figure_vectors=np.ones((1, 3), dtype=np.float32),
    )

    store.remove_document("a")
    new = Figure(2, tmp_path / "new.png", "Рис. 2 Новый", "Рис. 2 Новый")
    store.add_document(
        [_chunk("a")],
        np.ones((1, 3), dtype=np.float32),
        figures=[new],
        figure_vectors=np.ones((1, 3), dtype=np.float32),
    )

    assert [f for _, f in store.figures({"a"})] == [new]
