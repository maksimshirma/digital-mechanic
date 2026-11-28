from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol

from app.agent.search import FigureRef, Passage
from app.rag.embeddings import Embedder
from app.rag.figures import query_words, rank_numbered
from app.rag.glossary import Glossary
from app.rag.reranker import Reranker
from app.rag.store import IndexStore
from app.rag.types import Chunk, Figure

CANDIDATES = 20  # сколько кандидатов даёт каждый из двух поисков
RRF_K = 60  # константа RRF: чем больше, тем ровнее вклад мест в списке
ALL_VECTORS = 1_000_000  # «все»: косинус нужен и фрагментам, найденным только словами
MAX_FIGURES = 3  # рисунков в одном ответе


@dataclass(frozen=True)
class SearchSettings:
    """Порог близости (косинус вектора) и число фрагментов в выдаче."""

    threshold: float
    k: int = 5
    max_per_document: int = 3  # квота: от одного документа в выдаче без выбора документа
    # Порог рисунков: описания короткие, и общий порог пропускал чужие запросы («колёсные диски»)
    figure_threshold: float | None = None

    @property
    def for_figures(self) -> float:
        return self.threshold if self.figure_threshold is None else self.figure_threshold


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
        glossary: Glossary | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        self._store = store
        self._embedder = embedder
        self._documents = documents
        self._settings = settings
        self._glossary = glossary or Glossary()
        self._reranker = reranker

    def documents(self, engine_model: str) -> list[str]:
        return sorted(self._documents.searchable_documents(engine_model).values())

    def _titles(self, engine_model: str, document: str | None) -> dict[str, str]:
        titles = self._documents.searchable_documents(engine_model)
        if document is not None:
            titles = {id_: title for id_, title in titles.items() if title == document}
        return titles

    def figures(
        self,
        engine_model: str,
        query: str,
        document: str | None = None,
        prefer_pages: Collection[tuple[str, int]] = (),
    ) -> list[FigureRef]:
        """Рисунки по номеру из запроса или по смыслу описания; не больше `MAX_FIGURES`.

        Номер «рис. 8» ищется в подписях: среди совпавших первыми идут рисунки со страниц, которые
        агент уже нашёл поиском (`prefer_pages`: название документа, страница). Нет рисунка с этим
        номером или номера нет — гибридный поиск по описаниям с порогом, как у фрагментов.
        """
        titles = self._titles(engine_model, document)
        if not titles:
            return []
        records = self._store.figures(set(titles))
        chosen = rank_numbered(query, records, prefer_pages, titles)[:MAX_FIGURES]
        if not chosen:
            chosen = self._figures_by_meaning(query, titles)
        return [
            FigureRef(f.id, f.caption or f.description, titles[owner], f.page)
            for owner, f in chosen
        ]

    def _figures_by_meaning(self, query: str, titles: dict[str, str]) -> list[tuple[str, Figure]]:
        words = " ".join(query_words(query))
        if not words:
            return []
        ids = set(titles)
        vector = self._embedder.embed_queries([words])[0]
        by_vector = self._store.search_figure_vectors(vector, ALL_VECTORS, ids)
        by_words = self._store.search_figure_words(self._glossary.expand(words), CANDIDATES, ids)
        cosine = {hit.figure.id: hit.score for hit in by_vector}
        scores: dict[str, float] = {}
        found: dict[str, tuple[str, Figure]] = {}
        for ranked in (by_vector[:CANDIDATES], by_words):
            for place, hit in enumerate(ranked, start=1):
                found[hit.figure.id] = (hit.document_id, hit.figure)
                scores[hit.figure.id] = scores.get(hit.figure.id, 0.0) + 1 / (RRF_K + place)
        passed = [
            found[figure_id]
            for figure_id in sorted(scores, key=lambda i: -scores[i])
            if cosine.get(figure_id, -1.0) >= self._settings.for_figures
        ]
        return passed[:MAX_FIGURES]

    def search(self, engine_model: str, query: str, document: str | None = None) -> list[Passage]:
        titles = self._titles(engine_model, document)
        if not titles:
            return []
        ids = set(titles)
        vector = self._embedder.embed_queries([query])[0]
        by_vector = self._store.search_vectors(vector, ALL_VECTORS, ids)
        by_words = self._store.search_words(self._glossary.expand(query), CANDIDATES, ids)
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
        if self._reranker is not None and passed:
            passed = self._rerank(query, passed[:CANDIDATES])
        chosen = passed[: self._settings.k] if document else self._with_quota(passed)
        return [Passage(titles[c.document_id], c.page, c.text) for c in chosen]

    def _rerank(self, query: str, candidates: list[Chunk]) -> list[Chunk]:
        """Кандидаты выше порога по оценке кросс-энкодера; при равных оценках — порядок RRF."""
        scores = self._reranker.score(query, [c.search_text for c in candidates])
        order = sorted(range(len(candidates)), key=lambda i: (-scores[i], i))
        return [candidates[i] for i in order]

    def _with_quota(self, ranked: list[Chunk]) -> list[Chunk]:
        """Не больше квоты фрагментов от одного документа, пока у других есть фрагменты выше порога.

        Если других нет, квота не действует: оставшиеся места занимают отложенные фрагменты.
        """
        k, cap = self._settings.k, self._settings.max_per_document
        taken: list[Chunk] = []
        postponed: list[Chunk] = []
        per_document: dict[str, int] = {}
        for chunk in ranked:
            if len(taken) == k:
                break
            if per_document.get(chunk.document_id, 0) < cap:
                per_document[chunk.document_id] = per_document.get(chunk.document_id, 0) + 1
                taken.append(chunk)
            else:
                postponed.append(chunk)
        taken += postponed[: k - len(taken)]
        # порядок выдачи — по рангу RRF, как без квоты
        return sorted(taken, key=ranked.index)
