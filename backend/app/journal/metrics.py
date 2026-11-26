from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import JournalStep
from app.journal.records import KIND_SERVICE, KIND_STEP, OUTCOME_ANSWER, OUTCOME_LIMIT

type Journal = list[dict]

# Шаг с таким исходом закрывает обращение к агенту ответом механику
ANSWER_OUTCOMES = (OUTCOME_ANSWER, OUTCOME_LIMIT)


def _money(value: object) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal(0)


@dataclass(frozen=True)
class SessionMetrics:
    """Метрики одной сессии по её журналу."""

    cost: Decimal
    # Накопленная цена обращения на шаге, закрывшем его ответом: цена одного ответа агента
    answer_costs: list[Decimal] = field(default_factory=list)
    input_tokens: int = 0
    cached_tokens: int = 0


@dataclass(frozen=True)
class CostSummary:
    """Средние по набору сессий; пустой набор даёт нули."""

    sessions: int
    answers: int
    avg_session_cost: Decimal
    avg_answer_cost: Decimal
    cached_share: float


def session_metrics(journal: Journal) -> SessionMetrics:
    cost = Decimal(0)
    answer_costs: list[Decimal] = []
    input_tokens = cached_tokens = 0
    for entry in journal:
        if entry.get("kind") not in (KIND_STEP, KIND_SERVICE):
            continue
        price = entry.get("price") or {}
        cost += _money(price.get("step"))
        if entry["kind"] == KIND_STEP:
            tokens = entry.get("tokens") or {}
            input_tokens += tokens.get("input", 0)
            cached_tokens += tokens.get("cached", 0)
            if entry.get("outcome") in ANSWER_OUTCOMES:
                answer_costs.append(_money(price.get("request_total")))
    return SessionMetrics(cost, answer_costs, input_tokens, cached_tokens)


def summarize(journals: Iterable[Journal]) -> CostSummary:
    """Средняя цена сессии и ответа агента и доля входа из кэша по журналам сессий.

    В цену входят шаги LLM и вызовы ML. Сессия без шагов и вызовов в среднее не входит.
    """
    metrics = [
        m
        for journal in journals
        if any(e.get("kind") in (KIND_STEP, KIND_SERVICE) for e in journal)
        for m in [session_metrics(journal)]
    ]
    answers = [cost for m in metrics for cost in m.answer_costs]
    input_tokens = sum(m.input_tokens for m in metrics)
    cached_tokens = sum(m.cached_tokens for m in metrics)
    return CostSummary(
        sessions=len(metrics),
        answers=len(answers),
        avg_session_cost=sum((m.cost for m in metrics), Decimal(0)) / len(metrics)
        if metrics
        else Decimal(0),
        avg_answer_cost=sum(answers, Decimal(0)) / len(answers) if answers else Decimal(0),
        cached_share=cached_tokens / input_tokens if input_tokens else 0.0,
    )


def load_journals(db: Session, session_ids: Iterable[int] | None = None) -> list[Journal]:
    """Журналы сессий из базы: все или выбранные; каждый — содержимое записей по порядку."""
    query = select(JournalStep).order_by(JournalStep.session_id, JournalStep.position)
    if session_ids is not None:
        query = query.where(JournalStep.session_id.in_(list(session_ids)))
    journals: dict[int, Journal] = {}
    for step in db.scalars(query):
        journals.setdefault(step.session_id, []).append(step.content)
    return list(journals.values())
