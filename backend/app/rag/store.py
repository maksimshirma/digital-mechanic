import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import bm25s
import numpy as np
import Stemmer

from app.rag.glossary import normalize_for_words
from app.rag.types import Chunk, Figure

CHUNKS_FILE = "chunks.json"
VECTORS_FILE = "vectors.npy"
_STEMMER = Stemmer.Stemmer("russian")


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


class IndexStore(Protocol):
    """Хранилище индекса: векторы и поиск по словам. Реализация заменяема."""

    def add_document(self, chunks: list[Chunk], vectors: np.ndarray, version: int = 0) -> None: ...

    def document_version(self, document_id: str) -> int: ...

    def is_archived(self, document_id: str) -> bool: ...

    def remove_document(self, document_id: str) -> None: ...

    def set_archived(self, document_id: str, archived: bool) -> None: ...

    def has_document(self, document_id: str) -> bool: ...

    def search_vectors(
        self, query_vector: np.ndarray, k: int, document_ids: set[str] | None = None
    ) -> list[Hit]: ...

    def search_words(
        self, query: str, k: int, document_ids: set[str] | None = None
    ) -> list[Hit]: ...

    def figures(self, document_ids: set[str]) -> list[tuple[str, Figure]]: ...


# Слово из двух и более знаков или одна цифра: «S=17», «9» не теряются
_TOKEN = r"(?u)\b(?:\w\w+|\d)\b"


def _tokens(texts: list[str], **options):
    return bm25s.tokenize(
        [normalize_for_words(text) for text in texts],
        token_pattern=_TOKEN,
        stemmer=_STEMMER,
        stopwords=None,
        show_progress=False,
        **options,
    )


def _chunk_to_json(chunk: Chunk) -> dict:
    return {
        "text": chunk.text,
        "document_id": chunk.document_id,
        "page": chunk.page,
        "section": chunk.section,
        "engine_models": list(chunk.engine_models),
        "is_table": chunk.is_table,
        "context": chunk.context,
        "figures": [
            {"page": f.page, "path": str(f.path), "caption": f.caption} for f in chunk.figures
        ],
    }


def _chunk_from_json(data: dict) -> Chunk:
    return Chunk(
        text=data["text"],
        document_id=data["document_id"],
        page=data["page"],
        section=data["section"],
        engine_models=tuple(data["engine_models"]),
        figures=tuple(Figure(f["page"], Path(f["path"]), f["caption"]) for f in data["figures"]),
        is_table=data.get("is_table", False),
        context=data.get("context", ""),
    )


class NumpyBm25Store:
    """Векторы в numpy-файле, поиск по словам — `bm25s` со стеммером Snowball.

    Векторы дополняются, `bm25s` пересобирается целиком по всем фрагментам: на тысячи
    фрагментов это секунды, а `bm25s` дополняться не умеет. Индекс `bm25s` на диск не пишется:
    он строится при загрузке из текстов фрагментов. Архивные документы остаются в индексе,
    поиск их скрывает.
    """

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._chunks: list[Chunk] = []
        self._vectors = np.zeros((0, 0), dtype=np.float32)
        self._archived: set[str] = set()
        self._versions: dict[str, int] = {}
        self._bm25: bm25s.BM25 | None = None
        self._load()

    def _load(self) -> None:
        chunks_path = self.directory / CHUNKS_FILE
        if not chunks_path.is_file():
            return
        data = json.loads(chunks_path.read_text(encoding="utf-8"))
        self._chunks = [_chunk_from_json(item) for item in data["chunks"]]
        self._archived = set(data["archived"])
        self._versions = dict(data.get("versions", {}))
        self._vectors = np.load(self.directory / VECTORS_FILE)
        self._rebuild_bm25()

    def _save(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        payload = {
            "chunks": [_chunk_to_json(c) for c in self._chunks],
            "archived": sorted(self._archived),
            "versions": self._versions,
        }
        # Сначала векторы, потом метаданные: по chunks.json индекс считается целым
        vectors_tmp = self.directory / f"{VECTORS_FILE}.tmp.npy"
        np.save(vectors_tmp, self._vectors)
        os.replace(vectors_tmp, self.directory / VECTORS_FILE)
        chunks_tmp = self.directory / f"{CHUNKS_FILE}.tmp"
        chunks_tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(chunks_tmp, self.directory / CHUNKS_FILE)

    def _rebuild_bm25(self) -> None:
        if not self._chunks:
            self._bm25 = None
            return
        retriever = bm25s.BM25()
        retriever.index(_tokens([c.search_text for c in self._chunks]), show_progress=False)
        self._bm25 = retriever

    def is_archived(self, document_id: str) -> bool:
        return document_id in self._archived

    def document_version(self, document_id: str) -> int:
        """Версия разбора, которой документ попал в индекс; 0 — индекс старого формата."""
        return self._versions.get(document_id, 0)

    def add_document(self, chunks: list[Chunk], vectors: np.ndarray, version: int = 0) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("число векторов не совпадает с числом фрагментов")
        if not chunks:
            return
        self._chunks.extend(chunks)
        self._versions[chunks[0].document_id] = version
        self._vectors = (
            vectors.astype(np.float32)
            if self._vectors.size == 0
            else np.vstack([self._vectors, vectors.astype(np.float32)])
        )
        self._rebuild_bm25()
        self._save()

    def remove_document(self, document_id: str) -> None:
        keep = [i for i, c in enumerate(self._chunks) if c.document_id != document_id]
        if len(keep) == len(self._chunks):
            return
        self._chunks = [self._chunks[i] for i in keep]
        self._vectors = self._vectors[keep]
        self._archived.discard(document_id)
        self._versions.pop(document_id, None)
        self._rebuild_bm25()
        self._save()

    def set_archived(self, document_id: str, archived: bool) -> None:
        if archived:
            self._archived.add(document_id)
        else:
            self._archived.discard(document_id)
        if self._chunks:
            self._save()

    def has_document(self, document_id: str) -> bool:
        return any(c.document_id == document_id for c in self._chunks)

    def _mask(self, document_ids: set[str] | None) -> np.ndarray:
        return np.array(
            [
                c.document_id not in self._archived
                and (document_ids is None or c.document_id in document_ids)
                for c in self._chunks
            ],
            dtype=bool,
        )

    def search_vectors(
        self, query_vector: np.ndarray, k: int, document_ids: set[str] | None = None
    ) -> list[Hit]:
        if not self._chunks:
            return []
        scores = self._vectors @ query_vector.astype(np.float32)
        scores = np.where(self._mask(document_ids), scores, -np.inf)
        order = np.argsort(-scores)[:k]
        return [Hit(self._chunks[i], float(scores[i])) for i in order if np.isfinite(scores[i])]

    def figures(self, document_ids: set[str]) -> list[tuple[str, Figure]]:
        """Рисунки неархивных документов из `document_ids`: (id документа, рисунок), без повтора."""
        seen: set[str] = set()
        found: list[tuple[str, Figure]] = []
        for chunk in self._chunks:
            if chunk.document_id in self._archived or chunk.document_id not in document_ids:
                continue
            for figure in chunk.figures:
                if figure.id not in seen:
                    seen.add(figure.id)
                    found.append((chunk.document_id, figure))
        return found

    def search_words(self, query: str, k: int, document_ids: set[str] | None = None) -> list[Hit]:
        if self._bm25 is None:
            return []
        query_tokens = _tokens([query], return_ids=False)
        mask = self._mask(document_ids)
        if not mask.any():
            return []
        docs, scores = self._bm25.retrieve(
            query_tokens,
            k=min(k, int(mask.sum())),
            weight_mask=mask.astype(np.float32),
            show_progress=False,
        )
        return [
            Hit(self._chunks[int(i)], float(s))
            for i, s in zip(docs[0], scores[0], strict=True)
            if s > 0
        ]
