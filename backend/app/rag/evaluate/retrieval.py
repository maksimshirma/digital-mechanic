from collections.abc import Mapping
from dataclasses import dataclass

from app.agent.search import ManualSearch, Passage
from app.rag.evaluate.dataset import Question, QuestionType, Tag


@dataclass(frozen=True)
class RetrievalOutcome:
    """Выдача поиска на один вопрос набора."""

    question: Question
    passages: list[Passage]

    @property
    def hit(self) -> bool:
        """Эталонные документ и страница в выдаче: страница совпадает точно."""
        references = self.question.references
        return any((p.document, p.page) in references for p in self.passages)

    def foreign(self, documents: Mapping[str, tuple[str, ...]]) -> list[Passage]:
        """Фрагменты из руководств, которые не относятся к двигателю ТС вопроса."""
        engine = self.question.engine_model
        return [p for p in self.passages if engine not in documents.get(p.document, ())]


def run_retrieval(questions: list[Question], search: ManualSearch) -> list[RetrievalOutcome]:
    return [RetrievalOutcome(q, search.search(q.engine_model, q.question)) for q in questions]


@dataclass(frozen=True)
class RetrievalMetrics:
    """Метрики поиска на части набора: recall@k по вопросам с ответом, пустая выдача, чужие."""

    k: int
    answered: int
    hits: int
    traps: int
    traps_empty: int
    no_answer: int
    no_answer_empty: int
    foreign_passages: int
    table_answered: int = 0
    table_hits: int = 0

    @property
    def recall(self) -> float | None:
        return self.hits / self.answered if self.answered else None

    @property
    def table_recall(self) -> float | None:
        return self.table_hits / self.table_answered if self.table_answered else None


def retrieval_metrics(
    outcomes: list[RetrievalOutcome], documents: Mapping[str, tuple[str, ...]], k: int
) -> RetrievalMetrics:
    def of(kind: QuestionType) -> list[RetrievalOutcome]:
        return [o for o in outcomes if o.question.type == kind]

    answered, traps, no_answer = (of(kind) for kind in QuestionType)
    tables = [o for o in answered if Tag.TABLE in o.question.tags]
    return RetrievalMetrics(
        k=k,
        answered=len(answered),
        hits=sum(o.hit for o in answered),
        traps=len(traps),
        traps_empty=sum(not o.passages for o in traps),
        no_answer=len(no_answer),
        no_answer_empty=sum(not o.passages for o in no_answer),
        foreign_passages=sum(len(o.foreign(documents)) for o in outcomes),
        table_answered=len(tables),
        table_hits=sum(o.hit for o in tables),
    )
