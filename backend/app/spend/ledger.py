from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config.limits import LimitsConfig
from app.db.base import utcnow
from app.db.bootstrap import DEFAULT_SUBSCRIBER_ID
from app.db.models import SpendKind, SpendRecord, Subscriber
from app.llm.types import Usage
from app.spend.period import period_bounds

PER_MILLION = Decimal(1_000_000)


def llm_cost(usage: Usage, limits: LimitsConfig) -> Decimal:
    """Цена запроса: `usage.cost` OpenRouter, а без него — по прайсу из `limits.yaml`."""
    if usage.cost_usd is not None:
        return Decimal(str(usage.cost_usd))
    price = limits.llm_price
    fresh = max(usage.prompt_tokens - usage.cached_tokens, 0)
    return (
        fresh * price.input_per_1m
        + usage.cached_tokens * price.cached_input_per_1m
        + usage.completion_tokens * price.output_per_1m
    ) / PER_MILLION


@dataclass(frozen=True)
class SpendReport:
    """Расход подписчика за текущий период."""

    spent_usd: Decimal
    limit_usd: Decimal
    cycles: int
    period_start: datetime
    period_end: datetime

    @property
    def share(self) -> Decimal:
        return self.spent_usd / self.limit_usd

    @property
    def exceeded(self) -> bool:
        return self.spent_usd >= self.limit_usd


class SpendLedger:
    """Учёт платных вызовов подписчика; на хакатоне подписчик один."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        limits: LimitsConfig,
        subscriber_id: str = DEFAULT_SUBSCRIBER_ID,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._factory = factory
        self.limits = limits
        self._subscriber_id = subscriber_id
        self._clock = clock

    def record(self, kind: SpendKind, cost: Decimal, session_id: int | None = None) -> None:
        with self._factory() as db:
            db.add(
                SpendRecord(
                    subscriber_id=self._subscriber_id,
                    kind=kind,
                    cost_usd=cost,
                    session_id=session_id,
                    created_at=self._clock(),
                )
            )
            db.commit()

    def report(self) -> SpendReport:
        """Сумма записей с начала текущего периода; хранимого счётчика нет."""
        start, end = period_bounds(self.limits, self._clock())
        in_period = (
            SpendRecord.subscriber_id == self._subscriber_id,
            SpendRecord.created_at >= start,
            SpendRecord.created_at < end,
        )
        with self._factory() as db:
            subscriber = db.get(Subscriber, self._subscriber_id)
            spent = db.scalar(
                select(func.coalesce(func.sum(SpendRecord.cost_usd), 0)).where(*in_period)
            )
            cycles = db.scalar(
                select(func.count(distinct(SpendRecord.session_id))).where(*in_period)
            )
            return SpendReport(
                spent_usd=Decimal(spent),
                limit_usd=subscriber.limit_usd,
                cycles=cycles,
                period_start=start,
                period_end=end,
            )
