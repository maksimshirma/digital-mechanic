from decimal import Decimal

import pytest

from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.history import vehicle_history
from app.db.history_import import RecordedCheck, RecordedVehicle, import_history
from app.db.sessions import create_session
from app.db.tickets import save_ticket
from tests.rules_fixtures import stored

VEHICLE = "M333YK47"
OTHER = "P456AT178"


def ml(session_id: str, status: str = "anomaly", vehicle_id: str = VEHICLE) -> dict:
    return {"vehicle_id": vehicle_id, "session_id": session_id, "status": status}


def recorded(vehicle_id: str, *checks: tuple[str, str, str]) -> RecordedVehicle:
    return RecordedVehicle(
        vehicle_id=vehicle_id,
        sessions=[
            RecordedCheck(session_id=sid, checked_at=at, status=status)
            for sid, at, status in checks
        ],
    )


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'history.db'}", Decimal("1"))
    yield factory
    engine.dispose()


@pytest.fixture
def db(factory):
    with factory() as session:
        yield session


def labels(entries) -> list[str]:
    return [
        entry.check.ml_session_id if entry.kind == "check" else entry.ticket.ticket_id
        for entry in entries
    ]


def test_history_has_checks_including_failed_and_tickets_newest_first(db):
    session = create_session(db, VEHICLE)
    add_check(db, session, ml("S-0001", "check_failed"), None)
    add_check(db, session, ml("S-0002"), stored("S11"))
    save_ticket(db, session, "TKT-1", {"anomaly_type": "F08"})

    history = vehicle_history(db, VEHICLE)

    assert labels(history) == ["TKT-1", "S-0002", "S-0001"]
    assert [e.kind for e in history] == ["ticket", "check", "check"]
    assert history[2].check.ml_response["status"] == "check_failed"
    assert all(e.session.id == session.id for e in history)


def test_history_contains_only_the_vehicle_own_records(db):
    mine = create_session(db, VEHICLE)
    add_check(db, mine, ml("S-0001"), stored("S11"))
    other = create_session(db, OTHER)
    add_check(db, other, ml("S-0002", vehicle_id=OTHER), stored("S11"))
    save_ticket(db, other, "TKT-OTHER", {"anomaly_type": "F08"})

    assert labels(vehicle_history(db, VEHICLE)) == ["S-0001"]
    assert vehicle_history(db, "UNKNOWN") == []


def test_clean_database_history_has_imported_checks_and_new_ones_go_on_top(factory, db):
    import_history(
        factory,
        [
            recorded(
                VEHICLE,
                ("S-0004", "2026-10-08T07:20:00+03:00", "normal"),
                ("S-0005", "2026-10-29T15:20:00+03:00", "anomaly"),
                ("S-0006", "2026-11-19T14:50:00+03:00", "normal"),
            )
        ],
    )

    imported = vehicle_history(db, VEHICLE)

    # Последняя проверка (S-0006) не импортируется: её проигрывает заглушка поста
    assert labels(imported) == ["S-0005", "S-0004"]
    assert [e.session.source.value for e in imported] == ["import", "import"]

    session = create_session(db, VEHICLE)
    add_check(db, session, ml("S-0006", "normal"), stored("S00"))
    save_ticket(db, session, "TKT-1", {"anomaly_type": "F08"})

    assert labels(vehicle_history(db, VEHICLE)) == ["TKT-1", "S-0006", "S-0005", "S-0004"]


def test_limit_keeps_the_newest_records_of_both_kinds(db):
    session = create_session(db, VEHICLE)
    add_check(db, session, ml("S-0001"), stored("S11"))
    add_check(db, session, ml("S-0002"), stored("S11"))
    save_ticket(db, session, "TKT-1", {"anomaly_type": "F08"})

    assert labels(vehicle_history(db, VEHICLE, limit=1)) == ["TKT-1"]
    assert labels(vehicle_history(db, VEHICLE, limit=2)) == ["TKT-1", "S-0002"]
    assert labels(vehicle_history(db, VEHICLE, limit=10)) == ["TKT-1", "S-0002", "S-0001"]
    assert vehicle_history(db, VEHICLE, limit=0) == []


def test_limit_applies_to_checks_only_history_too(db):
    session = create_session(db, VEHICLE)
    for number in range(1, 5):
        add_check(db, session, ml(f"S-000{number}"), stored("S11"))

    assert labels(vehicle_history(db, VEHICLE, limit=3)) == ["S-0004", "S-0003", "S-0002"]


def test_negative_limit_is_rejected(db):
    with pytest.raises(ValueError):
        vehicle_history(db, VEHICLE, limit=-1)


def test_history_spans_several_sessions_of_the_vehicle(db):
    first = create_session(db, VEHICLE)
    add_check(db, first, ml("S-0001"), stored("S11"))
    second = create_session(db, VEHICLE)
    add_check(db, second, ml("S-0002"), stored("S11"))

    history = vehicle_history(db, VEHICLE)

    assert labels(history) == ["S-0002", "S-0001"]
    assert [e.session.id for e in history] == [second.id, first.id]
