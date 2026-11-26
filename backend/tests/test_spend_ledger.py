import asyncio
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import inspect, select

from app.adapters.result import Attempt, Failure, FailureScenario, Ok
from app.db.bootstrap import prepare_database
from app.db.engine import make_engine
from app.db.migrate import alembic_config
from app.db.models import DiagnosticSession, SpendKind, SpendRecord
from app.llm.types import LlmError, LlmReply, Usage
from app.spend.ledger import llm_cost
from app.spend.metered import MeteredLlm, MeteredMl
from tests.agent_fixtures import ScriptedLlm, button_script, make_adapters, ml_body, say
from tests.spend_fixtures import make_ledger, repository_limits
from tests.test_agent_photos import JPEG
from tests.test_agent_stream import (
    api,  # noqa: F401
    events,
)

NOW = datetime.now(UTC)


def attempts(*outcomes: str) -> tuple[Attempt, ...]:
    return tuple(Attempt(NOW, outcome) for outcome in outcomes)


@pytest.fixture
def ledger_db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'spend.db'}", Decimal("1"))
    yield factory, make_ledger(factory)
    engine.dispose()


def records(factory) -> list[SpendRecord]:
    with factory() as db:
        return list(db.scalars(select(SpendRecord).order_by(SpendRecord.id)))


class FakeLlm:
    def __init__(self, usage: Usage | None = None, error: Exception | None = None) -> None:
        self.usage = usage or Usage()
        self.error = error

    async def complete(self, messages, tools=None):
        if self.error:
            raise self.error
        return LlmReply(message=say("ok"), usage=self.usage, model="fake")


class StaticMl:
    def __init__(self, result) -> None:
        self.result = result

    async def diagnose(self, vehicle_id, session_id):
        return self.result


def test_migration_adds_table_to_database_created_before_it(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    command.upgrade(alembic_config(url), "0004")
    command.upgrade(alembic_config(url), "head")

    engine = make_engine(url)
    assert "spend_records" in inspect(engine).get_table_names()
    engine.dispose()


def test_cost_comes_from_usage_cost_when_present():
    limits = repository_limits()

    assert llm_cost(Usage(prompt_tokens=1000, cost_usd=0.0042), limits) == Decimal("0.0042")


def test_cost_falls_back_to_price_list():
    limits = repository_limits(
        llm_price={"input_per_1m": 2, "output_per_1m": 10, "cached_input_per_1m": 0.5}
    )
    usage = Usage(prompt_tokens=1_000_000, completion_tokens=100_000, cached_tokens=400_000)

    # 600k свежего входа × 2 + 400k из кэша × 0.5 + 100k выхода × 10
    assert llm_cost(usage, limits) == Decimal("1.2") + Decimal("0.2") + Decimal("1")


def test_llm_call_writes_record_with_session_and_cost(ledger_db):
    factory, ledger = ledger_db
    with factory() as db:
        from app.db.sessions import create_session
        from tests.agent_fixtures import CAR

        session_id = create_session(db, CAR).id
    llm = MeteredLlm(FakeLlm(Usage(cost_usd=0.002)), ledger, session_id=session_id)

    asyncio.run(llm.complete([], None))

    (record,) = records(factory)
    assert (record.kind, record.cost_usd, record.session_id) == (
        SpendKind.LLM,
        Decimal("0.002"),
        session_id,
    )
    assert record.subscriber_id == "default" and record.created_at is not None


def test_plate_recognition_is_recorded_without_session(ledger_db):
    factory, ledger = ledger_db
    llm = MeteredLlm(FakeLlm(Usage(cost_usd=0.001)), ledger, SpendKind.PLATE)

    asyncio.run(llm.complete([], None))

    (record,) = records(factory)
    assert record.kind is SpendKind.PLATE and record.session_id is None


def test_failed_llm_call_is_not_charged(ledger_db):
    factory, ledger = ledger_db
    llm = MeteredLlm(FakeLlm(error=LlmError("503", retryable=True)), ledger)

    with pytest.raises(LlmError):
        asyncio.run(llm.complete([], None))

    assert records(factory) == []


@pytest.mark.parametrize(
    ("result", "paid"),
    [
        (Ok(ml_body(), attempts("200")), 1),
        (Ok(ml_body(status="check_failed"), attempts("200")), 1),
        (Failure(FailureScenario.BAD_RESPONSE, "x", attempts=attempts("200")), 1),
        (Ok(ml_body(), attempts("500", "таймаут", "200")), 1),
        (Failure(FailureScenario.ML_UNAVAILABLE, "x", attempts=attempts("500", "500", "500")), 0),
        (Failure(FailureScenario.ML_UNAVAILABLE, "x", attempts=attempts("таймаут")), 0),
        (Failure(FailureScenario.ML_UNAVAILABLE, "x", attempts=attempts("отказ в соединении")), 0),
        (Failure(FailureScenario.NOT_FOUND, "x", attempts=attempts("404")), 0),
    ],
)
def test_ml_is_charged_only_for_answered_attempts(ledger_db, result, paid):
    factory, ledger = ledger_db

    asyncio.run(MeteredMl(StaticMl(result), ledger, None).diagnose("V1", "S-1"))

    got = records(factory)
    assert len(got) == paid
    assert all(r.kind is SpendKind.ML and r.cost_usd == Decimal("0.01") for r in got)


def test_every_answered_retry_is_a_separate_record(ledger_db):
    factory, ledger = ledger_db
    result = Failure(FailureScenario.BAD_RESPONSE, "x", attempts=attempts("200", "200"))

    asyncio.run(MeteredMl(StaticMl(result), ledger, None).diagnose("V1", "S-1"))

    assert len(records(factory)) == 2


def test_agent_stream_records_llm_and_ml_with_session(api):  # noqa: F811
    client, state, factory, session_id = api
    state.adapters = make_adapters(Ok(ml_body(), attempts("200")))
    state.llm = ScriptedLlm(*button_script())

    got = events(client.post(f"/api/sessions/{session_id}/agent/stream", json={"kind": "button"}))

    assert got[-1][0] == "done"
    rows = records(factory)
    assert [r.kind for r in rows].count(SpendKind.ML) == 1
    assert [r.kind for r in rows].count(SpendKind.LLM) >= 3
    with factory() as db:
        number = db.scalar(select(DiagnosticSession.id))
    assert {r.session_id for r in rows} == {number}


def test_plate_endpoint_records_without_session(api):  # noqa: F811
    client, state, factory, _ = api
    state.llm = ScriptedLlm(say("Р456АТ178"))

    client.post("/api/plate/recognize", json={"image": JPEG})

    (record,) = records(factory)
    assert record.kind is SpendKind.PLATE and record.session_id is None
