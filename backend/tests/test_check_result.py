from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import inspect, text

from app.db.bootstrap import prepare_database
from app.db.checks import add_check, is_valid, stored_result
from app.db.engine import make_engine
from app.db.migrate import alembic_config, upgrade_to_head
from app.db.sessions import create_session
from app.rules.result import ScenarioResult
from tests.rules_fixtures import S0003, S0061, S0079, S0178, check

VEHICLE = "X000XX00"

S16_RESULT = ScenarioResult(
    scenario="S16",
    base="S14",
    modifiers=("S16", "S15"),
    action="scenario.S16.action",
    ticket="offer",
    urgency="high",
    notify_chief=False,
)


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'result.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


def test_migration_applies_on_database_created_before_it(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    command.upgrade(alembic_config(url), "0002")
    engine = make_engine(url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO subscribers (id, limit_usd) VALUES ('default', 1)"))
        connection.execute(
            text(
                "INSERT INTO sessions (vehicle_id, subscriber_id, status, source, created_at)"
                " VALUES ('X000XX00', 'default', 'completed', 'import', '2026-10-01 10:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO checks (session_id, ml_session_id, ml_response, scenario, checked_at)"
                " VALUES (1, 'S-0001', '{\"status\": \"normal\"}', NULL, '2026-10-01 10:00:00')"
            )
        )

    upgrade_to_head(url)

    columns = {column["name"] for column in inspect(engine).get_columns("checks")}
    assert "scenario_result" in columns
    with engine.connect() as connection:
        row = connection.execute(text("SELECT ml_session_id, scenario_result FROM checks")).one()
    assert tuple(row) == ("S-0001", None)
    engine.dispose()


def test_add_check_stores_main_scenario_and_full_result(db):
    session = create_session(db, VEHICLE)

    saved = add_check(db, session, {**S0178, "vehicle_id": VEHICLE}, S16_RESULT)

    db.expire_all()
    assert saved.scenario == "S16"
    assert stored_result(saved) == S16_RESULT
    assert saved.scenario_result["modifiers"] == ["S16", "S15"]


def test_check_without_result_stores_nothing(db):
    session = create_session(db, VEHICLE)

    saved = add_check(db, session, S0003, None)

    assert (saved.scenario, saved.scenario_result, stored_result(saved)) == (None, None, None)


def result_of(scenario: str, base: str | None = None) -> ScenarioResult:
    return ScenarioResult(
        scenario=scenario,
        base=base or scenario,
        modifiers=(),
        action=f"scenario.{scenario}.action",
        ticket="none",
        urgency=None,
        notify_chief=scenario == "S19",
    )


@pytest.mark.parametrize(
    ("response", "result", "valid"),
    [
        (S0003, result_of("S30"), False),
        ({**S0079, "vehicle_id": VEHICLE}, result_of("S19", "S11"), False),
        (check("S-0002", "anomaly", "F01", 0.3, 0.9), result_of("S14"), True),
        (S0061 | {"vehicle_id": VEHICLE}, result_of("S11"), True),
    ],
)
def test_validity_follows_stored_scenario(db, response, result, valid):
    session = create_session(db, VEHICLE)

    assert is_valid(add_check(db, session, response, result)) is valid
