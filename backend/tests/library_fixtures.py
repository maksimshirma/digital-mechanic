import numpy as np

from app.db.engine import make_engine, make_session_factory
from app.db.migrate import upgrade_to_head
from app.library.service import DocumentLibrary
from app.rag.starter import DataDirs
from app.rag.store import NumpyBm25Store

FLEET = {"ЯМЗ-236М2", "ЗМЗ-5234.10"}


class FakeEmbedder:
    def __init__(self, fail: Exception | None = None) -> None:
        self.fail = fail

    def embed_passages(self, texts):
        if self.fail:
            raise self.fail
        return np.ones((len(texts), 3), dtype=np.float32)

    def embed_queries(self, texts):
        return np.ones((len(texts), 3), dtype=np.float32)


def make_library(tmp_path, *, embedder=None, max_bytes=150 * 1024 * 1024):
    url = f"sqlite:///{tmp_path / 'lib.db'}"
    upgrade_to_head(url)
    engine = make_engine(url)
    session_factory = make_session_factory(engine)
    dirs = DataDirs(tmp_path / "data")
    store = NumpyBm25Store(dirs.index)
    library = DocumentLibrary(
        session_factory, store, embedder or FakeEmbedder(), dirs, FLEET, max_bytes=max_bytes
    )
    library.start()
    return library, store, dirs, session_factory, engine
