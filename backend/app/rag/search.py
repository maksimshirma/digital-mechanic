from dataclasses import dataclass
from typing import Protocol

from app.agent.search import Passage
from app.rag.embeddings import Embedder
from app.rag.store import IndexStore
from app.rag.types import Chunk

CANDIDATES = 20  # сколько кандидатов даёт каждый из двух поисков
RRF_K = 60  # константа RRF: чем больше, тем ровнее вклад мест в списке
ALL_VECTORS = 1_000_000  # «все»: косинус нужен и фрагментам, найденным только словами


@dataclass(frozen=True)
class SearchSettings:
    """Порог близости (косинус вектора) и число фрагментов в выдаче."""

    threshold: float
    k: int = 5


class EngineDocuments(Protocol):
    """Документы библиотеки, которые участвуют в поиске по двигателю: id -> название."""

    def searchable_documents(self, engine_model: str) -> dict[str, str]: ...


class HybridManualSearch:
    """Поиск по руководствам двигателя ТС: вектор + слова, слияние RRF, порог на косинус.

    Порог применяется к косинусу вектора: у BM25 и у суммы RRF нет шкалы, по которой можно
    отличить хороший фрагмент от случайного. Фрагмент ниже порога отсекается, даже если его
    нашли слова. Пустой список — «нет данных»; сбой индекса или эмбеддингов — исключение.
    """

    available = True

    def __init__(
        self,
        store: IndexStore,
        embedder: Embedder,
        documents: EngineDocuments,
        settings: SearchSettings,
    ) -> None:
        self._store = store
        self._embedder = embedder
        self._documents = documents
        self._settings = settings

    def search(self, engine_model: str, query: str) -> list[Passage]:
        titles = self._documents.searchable_documents(engine_model)
        if not titles:
            return []
        ids = set(titles)
        vector = self._embedder.embed_queries([query])[0]
        by_vector = self._store.search_vectors(vector, ALL_VECTORS, ids)
        by_words = self._store.search_words(query, CANDIDATES, ids)
        cosine = {hit.chunk: hit.score for hit in by_vector}
        scores: dict[Chunk, float] = {}
        for ranked in (by_vector[:CANDIDATES], by_words):
            for place, hit in enumerate(ranked, start=1):
                scores[hit.chunk] = scores.get(hit.chunk, 0.0) + 1 / (RRF_K + place)
        passed = [
            chunk
            for chunk in sorted(scores, key=lambda c: -scores[c])
            if cosine.get(chunk, -1.0) >= self._settings.threshold
        ]
        return [
            Passage(titles[chunk.document_id], chunk.page, chunk.text)
            for chunk in passed[: self._settings.k]
        ]
