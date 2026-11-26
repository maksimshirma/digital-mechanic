import hashlib
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.config.manuals import ManualEntry, ManualsConfig
from app.config.paths import PROJECT_ROOT
from app.rag.embeddings import Embedder
from app.rag.parsing import parse_pdf
from app.rag.store import IndexStore

log = logging.getLogger(__name__)

EMBED_BATCH = 32


@dataclass(frozen=True)
class DataDirs:
    """Папки данных приложения; `data/` в git не хранится."""

    root: Path = PROJECT_ROOT / "data"

    @property
    def manuals(self) -> Path:
        return self.root / "manuals"

    @property
    def uploads(self) -> Path:
        return self.root / "uploads"

    @property
    def index(self) -> Path:
        return self.root / "index"

    @property
    def figures(self) -> Path:
        return self.index / "figures"


def starter_document_id(file: str) -> str:
    """Стабильный id стартового документа по имени файла из манифеста."""
    return "starter-" + hashlib.sha1(file.encode("utf-8")).hexdigest()[:10]


def index_pdf(
    path: Path,
    document_id: str,
    engine_models: tuple[str, ...],
    store: IndexStore,
    embedder: Embedder,
    dirs: DataDirs,
) -> int:
    """Разбирает PDF, считает эмбеддинги и кладёт документ в индекс; возвращает число фрагментов."""
    chunks = parse_pdf(path, document_id, engine_models, dirs.figures / document_id)
    if not chunks:
        return 0
    vectors = []
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = [c.text for c in chunks[start : start + EMBED_BATCH]]
        vectors.extend(embedder.embed_passages(batch))
    store.add_document(chunks, np.vstack(vectors))
    return len(chunks)


def stage_manual(entry: ManualEntry, source_dir: Path, dirs: DataDirs) -> Path | None:
    target = dirs.manuals / entry.file
    if target.is_file():
        return target
    source = source_dir / entry.file
    if not source.is_file():
        log.error("стартовое руководство не найдено: %s", source)
        return None
    dirs.manuals.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    shutil.copyfile(source, partial)
    partial.replace(target)
    return target


def build_starter_index(
    manuals: ManualsConfig,
    source_dir: Path,
    store: IndexStore,
    embedder: Embedder,
    dirs: DataDirs,
) -> list[str]:
    """Копирует руководства в `data/manuals/` и индексирует недостающие.

    Готовые документы пропускаются: повторный запуск ничего не пересобирает, прерванная
    сборка достраивается (документ попадает в индекс целиком или не попадает совсем).
    Возвращает id документов, проиндексированных за этот вызов.
    """
    built = []
    for entry in manuals.manuals:
        document_id = starter_document_id(entry.file)
        if store.has_document(document_id):
            continue
        path = stage_manual(entry, source_dir, dirs)
        if path is None:
            continue
        try:
            index_pdf(path, document_id, tuple(entry.engine_models), store, embedder, dirs)
        except Exception:
            log.exception("стартовое руководство не проиндексировано: %s", entry.file)
            continue
        built.append(document_id)
    return built
