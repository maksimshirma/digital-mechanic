from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.db.bootstrap import prepare_database
from app.db.models import SpendKind
from app.db.sessions import create_session
from app.spend.ledger import SpendLedger
from app.spend.period import period_bounds
from tests.agent_fixtures import CAR
from tests.spend_fixtures import repository_limits

MSK = ZoneInfo("Europe/Moscow")


def moscow(*args) -> datetime:
    return datetime(*args, tzinfo=MSK).astimezone(UTC)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def env(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'usage.db'}", Decimal("2"))
    clock = Clock(moscow(2026, 11, 26, 12, 0))

    def ledger(**overrides) -> SpendLedger:
        return SpendLedger(factory, repository_limits(**overrides), clock=clock)

    yield factory, clock, ledger
    engine.dispose()


def test_day_bounds_follow_timezone():
    limits = repository_limits()

    start, end = period_bounds(limits, moscow(2026, 11, 26, 23, 59))

    assert (start, end) == (moscow(2026, 11, 26), moscow(2026, 11, 27))


def test_month_bounds_start_on_the_first():
    limits = repository_limits(period="month")

    assert period_bounds(limits, moscow(2026, 12, 31, 23, 0)) == (
        moscow(2026, 12, 1),
        moscow(2027, 1, 1),
    )
    assert period_bounds(limits, moscow(2026, 11, 1, 0, 0))[0] == moscow(2026, 11, 1)


def test_spent_is_sum_of_records_since_period_start(env):
    _, clock, ledger = env
    ledger = ledger()
    clock.now = moscow(2026, 11, 25, 23, 59)
    ledger.record(SpendKind.LLM, Decimal("0.5"))
    clock.now = moscow(2026, 11, 26, 0, 0)
    ledger.record(SpendKind.LLM, Decimal("0.123456"))
    ledger.record(SpendKind.ML, Decimal("0.01"))
    clock.now = moscow(2026, 11, 26, 15, 0)

    report = ledger.report()

    assert report.spent_usd == Decimal("0.133456")
    assert report.limit_usd == Decimal("2")
    assert (report.period_start, report.period_end) == (moscow(2026, 11, 26), moscow(2026, 11, 27))


def test_new_day_starts_from_zero(env):
    _, clock, ledger = env
    ledger = ledger()
    ledger.record(SpendKind.LLM, Decimal("1"))
    clock.now = moscow(2026, 11, 27, 0, 0)

    assert ledger.report().spent_usd == Decimal("0")


def test_period_change_moves_bounds_without_code_change(env):
    _, clock, ledger = env
    clock.now = moscow(2026, 11, 3, 10, 0)
    day = ledger()
    day.record(SpendKind.LLM, Decimal("0.4"))
    clock.now = moscow(2026, 11, 20, 10, 0)
    day.record(SpendKind.LLM, Decimal("0.1"))

    assert day.report().spent_usd == Decimal("0.1")
    month = ledger(period="month")
    assert month.report().spent_usd == Decimal("0.5")
    assert month.report().period_start == moscow(2026, 11, 1)


def test_cycles_are_sessions_with_spend_in_period(env):
    factory, _, ledger = env
    ledger = ledger()
    with factory() as db:
        first = create_session(db, CAR).id
        second = create_session(db, CAR).id
        create_session(db, CAR)  # сессия без расхода не считается
    ledger.record(SpendKind.LLM, Decimal("0.1"), first)
    ledger.record(SpendKind.LLM, Decimal("0.1"), first)
    ledger.record(SpendKind.ML, Decimal("0.01"), second)
    ledger.record(SpendKind.PLATE, Decimal("0.01"))

    assert ledger.report().cycles == 2


def test_exceeded_at_limit_and_share(env):
    _, _, ledger = env
    ledger = ledger()
    ledger.record(SpendKind.LLM, Decimal("1.5"))
    assert not ledger.report().exceeded and ledger.report().share == Decimal("0.75")

    ledger.record(SpendKind.LLM, Decimal("0.5"))

    assert ledger.report().exceeded


def test_usage_endpoint_returns_all_fields_to_chief(env, strict_access):
    _, _, ledger = env
    ledger = ledger()
    ledger.record(SpendKind.LLM, Decimal("1.7"), None)
    state = strict_access.app.state
    state.ledger = ledger
    strict_access.post("/api/auth/login", json={"code": "demo-chief"})

    body = strict_access.get("/api/subscription/usage").json()

    assert body == {
        "spent_usd": 1.7,
        "limit_usd": 2.0,
        "share": 0.85,
        "warning": True,
        "cycles": 0,
        "period_start": "2026-11-26T00:00:00+03:00",
        "period_end": "2026-11-27T00:00:00+03:00",
    }
    del state.ledger


def test_usage_endpoint_is_forbidden_for_mechanic(strict_access):
    strict_access.post("/api/auth/login", json={"code": "demo"})

    assert strict_access.get("/api/subscription/usage").status_code == 403
