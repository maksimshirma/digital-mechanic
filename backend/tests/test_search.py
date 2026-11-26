from decimal import Decimal

import pytest

from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.history_import import RecordedCheck, RecordedVehicle, import_history
from app.db.models import JournalStep
from app.db.search import SessionDetails, find_sessions, get_journal, parse_session_id
from app.db.sessions import create_session
from app.db.tickets import save_draft, save_ticket
from tests.rules_fixtures import stored

VEHICLE = "M333YK47"


def ml(session_id: str, status: str = "anomaly") -> dict:
    return {"vehicle_id": VEHICLE, "session_id": session_id, "status": status}


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'search.db'}", Decimal("1"))
    yield factory
    engine.dispose()


@pytest.fixture
def db(factory):
    with factory() as session:
        yield session


def test_own_id_is_found_with_checks_draft_and_ticket(db):
    session = create_session(db, VEHICLE)
    add_check(db, session, ml("S-0001", "check_failed"), None)
    add_check(db, session, ml("S-0002"), stored("S11"))
    save_draft(db, session, {"urgency": "medium"})
    save_ticket(db, session, "TKT-1", {"anomaly_type": "F08"})

    [found] = find_sessions(db, "DS-000001")

    assert isinstance(found, SessionDetails)
    assert found.session.id == session.id
    assert [c.ml_session_id for c in found.checks] == ["S-0001", "S-0002"]
    assert found.draft.fields == {"urgency": "medium"}
    assert found.ticket.ticket_id == "TKT-1"


@pytest.mark.parametrize("query", ["DS-000001", "ds-1", " DS-000001 ", "Ds - 1", "DS000001", "ds1"])
def test_own_id_is_normalized(db, query):
    session = create_session(db, VEHICLE)

    assert [d.session.id for d in find_sessions(db, query)] == [session.id]


def test_missing_own_id_gives_empty_result(db):
    create_session(db, VEHICLE)

    assert find_sessions(db, "DS-000099") == []
    assert find_sessions(db, "DS-0") == []


@pytest.mark.parametrize("query", ["", "hello", "DS-", "X-0001", "DS-1-2"])
def test_unknown_format_gives_empty_result(db, query):
    create_session(db, VEHICLE)

    assert find_sessions(db, query) == []


def test_session_without_draft_and_ticket(db):
    create_session(db, VEHICLE)

    [found] = find_sessions(db, "DS-1")

    assert found.checks == [] and found.draft is None and found.ticket is None


def test_search_by_ml_session_id_finds_any_check_of_session(db):
    session = create_session(db, VEHICLE)
    add_check(db, session, ml("S-0010", "check_failed"), None)
    add_check(db, session, ml("S-0011"), stored("S11"))

    assert [d.session.id for d in find_sessions(db, "S-0010")] == [session.id]
    assert [d.session.id for d in find_sessions(db, "s-0011")] == [session.id]
    assert [d.session.id for d in find_sessions(db, " S-0011 ")] == [session.id]
    assert find_sessions(db, "S-0012") == []


def test_same_ml_session_id_returns_all_sessions_newest_first_including_imported(factory, db):
    imported = RecordedVehicle(
        vehicle_id=VEHICLE,
        sessions=[
            RecordedCheck(
                session_id="S-0005", checked_at="2026-10-29T15:20:00+03:00", status="anomaly"
            ),
            RecordedCheck(
                session_id="S-0006", checked_at="2026-11-19T14:50:00+03:00", status="normal"
            ),
        ],
    )
    import_history(factory, [imported])
    first = create_session(db, VEHICLE)
    add_check(db, first, ml("S-0005"), stored("S11"))
    second = create_session(db, VEHICLE)
    add_check(db, second, ml("S-0005"), stored("S11"))

    found = find_sessions(db, "S-0005")

    assert [d.session.id for d in found] == [second.id, first.id, 1]
    assert [d.session.source.value for d in found] == ["live", "live", "import"]


def test_result_has_no_journal_and_journal_is_a_separate_call(db):
    session = create_session(db, VEHICLE)
    db.add_all(
        [
            JournalStep(session_id=session.id, position=2, content={"step": "second"}),
            JournalStep(session_id=session.id, position=1, content={"step": "first"}),
        ]
    )
    db.commit()

    [found] = find_sessions(db, "DS-1")

    assert not hasattr(found, "journal")
    assert [s.content["step"] for s in get_journal(db, found.session.id)] == ["first", "second"]
    assert get_journal(db, 999) == []


def test_parse_session_id():
    assert parse_session_id("DS-000042") == 42
    assert parse_session_id("S-0042") is None
    assert parse_session_id("x") is None
