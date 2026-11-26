from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.result import Result
from app.config.limits import LimitsConfig
from app.db.models import JournalStep
from app.journal.pricing import llm_cost, ml_call_cost
from app.journal.records import (
    KIND_ALERT,
    KIND_SERVICE,
    KIND_STEP,
    AlertType,
    alert_content,
)
from app.journal.sanitize import sanitize_content
from app.llm.types import Usage

# Два параллельных писателя могут взять один `position`: уникальный ключ ловит второго
WRITE_ATTEMPTS = 3

# Ответ ML, за который списывается цена вызова; таймаут, отказ соединения и 5xx не списываются
PAID_OUTCOME = "200"


class Journal(Protocol):
    @property
    def last_step(self) -> int | None:
        """`position` последнего записанного шага агента: к нему привязываются тревоги."""
        ...

    def llm_price(self, usage: Usage) -> Decimal:
        """Цена шага LLM."""
        ...

    def ml_price(self, result: Result) -> Decimal:
        """Цена вызова ML: по числу попыток, получивших ответ 200."""
        ...

    def record(self, kind: str, content: dict, price: Decimal = Decimal(0)) -> int:
        """Добавляет запись в конец журнала, возвращает её `position`.

        Шаг и вызов сервиса получают в `price` цену шага и накопленные цены.
        """
        ...

    def update(self, position: int, kind: str, content: dict) -> None:
        """Заменяет содержимое записи: шаг дописывается, когда известны наблюдения."""
        ...


class JournalRecorder:
    """Запись журнала одной сессии на одно обращение к агенту.

    Очищает содержимое, берёт следующий `position` и считает накопленные цены: за обращение
    (с нуля для каждого экземпляра) и за сессию (продолжает цену прошлых записей журнала).
    """

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        session_id: int,
        secrets: Iterable[str],
        limits: LimitsConfig,
        image_paths: Mapping[str, str] | None = None,
    ) -> None:
        self._factory = session_factory
        self._session_id = session_id
        self._secrets = list(secrets)
        self._limits = limits
        self._image_paths = image_paths
        self._last_step: int | None = None
        self._request_total = Decimal(0)
        self._session_total: Decimal | None = None
        self._budget_alerted = False

    @property
    def last_step(self) -> int | None:
        return self._last_step

    def llm_price(self, usage: Usage) -> Decimal:
        return llm_cost(usage, self._limits)

    def ml_price(self, result: Result) -> Decimal:
        paid = sum(1 for attempt in result.attempts if attempt.outcome == PAID_OUTCOME)
        return ml_call_cost(self._limits) * paid

    def _clean(self, kind: str, content: dict) -> dict:
        return sanitize_content({"kind": kind, **content}, self._secrets, self._image_paths)

    def _previous_session_total(self, db: Session) -> Decimal:
        rows = db.scalars(
            select(JournalStep)
            .where(JournalStep.session_id == self._session_id)
            .order_by(JournalStep.position.desc())
        )
        for row in rows:
            total = (row.content.get("price") or {}).get("session_total")
            if total is not None:
                return Decimal(str(total))
        return Decimal(0)

    def _with_price(self, db: Session, kind: str, content: dict, price: Decimal) -> dict:
        if kind not in (KIND_STEP, KIND_SERVICE):
            return content
        if self._session_total is None:
            self._session_total = self._previous_session_total(db)
        self._request_total += price
        self._session_total += price
        priced = {
            "step": float(price),
            "request_total": float(self._request_total),
            "session_total": float(self._session_total),
        }
        return {**content, "price": priced}

    def record(self, kind: str, content: dict, price: Decimal = Decimal(0)) -> int:
        for attempt in range(1, WRITE_ATTEMPTS + 1):
            with self._factory() as db:
                last = db.scalar(
                    select(func.max(JournalStep.position)).where(
                        JournalStep.session_id == self._session_id
                    )
                )
                position = (last or 0) + 1
                priced = self._with_price(db, kind, content, price)
                db.add(
                    JournalStep(
                        session_id=self._session_id,
                        position=position,
                        content=self._clean(kind, priced),
                    )
                )
                try:
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    # Цена этой попытки в итоги не входит: повтор посчитает её заново
                    self._request_total -= price
                    self._session_total = (self._session_total or Decimal(0)) - price
                    if attempt == WRITE_ATTEMPTS:
                        raise
                else:
                    if kind == KIND_STEP:
                        self._last_step = position
                    self._check_budget()
                    return position
        raise AssertionError("недостижимо: последняя попытка возвращает или бросает")

    def _check_budget(self) -> None:
        """Первое превышение бюджета обращения пишет тревогу; повторно в этом обращении — нет."""
        budget = self._limits.step_budget_usd
        if self._budget_alerted or self._request_total <= budget:
            return
        self._budget_alerted = True
        text = f"Цена обращения {self._request_total:f} USD превысила бюджет {budget:f} USD"
        self.record(KIND_ALERT, alert_content(AlertType.BUDGET, text, self._last_step))

    def update(self, position: int, kind: str, content: dict) -> None:
        with self._factory() as db:
            step = db.scalars(
                select(JournalStep).where(
                    JournalStep.session_id == self._session_id, JournalStep.position == position
                )
            ).one()
            # Цены записаны при создании шага; дописываются только наблюдения
            price = step.content.get("price")
            step.content = self._clean(kind, {**content, "price": price} if price else content)
            db.commit()
