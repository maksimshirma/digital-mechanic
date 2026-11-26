from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.db.bootstrap import prepare_database
from app.db.checks import InvalidMLResponse, add_check, is_valid, last_valid_check
from app.db.models import Check, SessionStatus
from app.db.sessions import SessionClosedError, complete_session, create_session
from tests.rules_fixtures import stored

VEHICLE = "M333YK47"


def ml(session_id: str, status: str = "normal", vehicle_id: str = VEHICLE, **extra) -> dict:
    return {
        "vehicle_id": vehicle_id,
        "session_id": session_id,
        "status": status,
        "anomaly_type": None,
        "anomaly_score": 0.2,
        "model_version": "mock-v1",
        **extra,
    }


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'checks.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


@pytest.fixture
def session(db):
    return create_session(db, VEHICLE)


def count_checks(db) -> int:
    return db.scalar(select(func.count()).select_from(Check))


def test_check_keeps_ml_session_id_response_scenario_and_time(db, session):
    response = ml("S-0005", "anomaly", anomaly_type="F08", description="Жёсткая работа")

    check = add_check(db, session, response, stored("S11"))

    db.expire_all()
    saved = db.get(Check, check.id)
    assert saved.session_id == session.id
    assert saved.ml_session_id == "S-0005"
    assert saved.ml_response == response
    assert saved.scenario == "S11"
    assert saved.checked_at.tzinfo is not None


def test_two_records_in_a_row_make_two_checks_and_last_valid_wins(db, session):
    add_check(db, session, ml("S-0010", "check_failed", anomaly_score=None), None)
    add_check(db, session, ml("S-0011"), stored("S00"))

    assert count_checks(db) == 2
    assert last_valid_check(db, session).ml_session_id == "S-0011"


def test_last_valid_skips_later_invalid_checks(db, session):
    add_check(db, session, ml("S-0001", "anomaly", anomaly_type="F08"), stored("S10"))
    add_check(db, session, ml("S-0002", "check_failed"), None)
    add_check(db, session, ml("S-0003", "anomaly", anomaly_type="F01"), stored("S19"))

    assert last_valid_check(db, session).ml_session_id == "S-0001"


def test_no_valid_checks_gives_none(db, session):
    assert last_valid_check(db, session) is None

    add_check(db, session, ml("S-0001", "check_failed"), None)

    assert last_valid_check(db, session) is None


def test_validity_rules(db, session):
    failed = add_check(db, session, ml("S-0001", "check_failed"), None)
    no_conclusion = add_check(db, session, ml("S-0002", "anomaly"), stored("S19"))
    unsure = add_check(db, session, ml("S-0003", "anomaly"), stored("S14"))
    normal = add_check(db, session, ml("S-0004"), stored("S00"))
    unknown_scenario = add_check(db, session, ml("S-0005"), None)

    assert [is_valid(c) for c in (failed, no_conclusion, unsure, normal, unknown_scenario)] == [
        False,
        False,
        True,
        True,
        True,
    ]


def test_validity_is_not_stored(db, session):
    columns = {column.name for column in Check.__table__.columns}

    assert not any("valid" in name for name in columns)


@pytest.mark.parametrize(
    "broken",
    [
        {"detail": "Not Found"},
        {"vehicle_id": VEHICLE, "session_id": "S-1"},
        {"vehicle_id": VEHICLE, "session_id": "S-1", "status": "weird"},
    ],
)
def test_ml_failure_adds_no_check_and_session_stays_active(db, session, broken):
    with pytest.raises(InvalidMLResponse):
        add_check(db, session, broken, None)

    assert count_checks(db) == 0
    assert session.status is SessionStatus.ACTIVE


def test_response_for_another_vehicle_is_rejected(db, session):
    with pytest.raises(InvalidMLResponse, match="P456AT178"):
        add_check(db, session, ml("S-0001", vehicle_id="P456AT178"), None)

    assert count_checks(db) == 0


def test_completed_session_rejects_new_check(db, session):
    complete_session(db, session)

    with pytest.raises(SessionClosedError):
        add_check(db, session, ml("S-0001"), stored("S00"))

    assert count_checks(db) == 0
