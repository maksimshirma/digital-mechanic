from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.models import Check, Draft, EndReason, SessionStatus, Ticket
from app.db.sessions import SessionClosedError, create_session
from app.db.tickets import (
    DraftMissingError,
    NoValidCheckError,
    confirm_draft,
    get_draft,
    save_draft,
    save_ticket,
)
from tests.rules_fixtures import stored

VEHICLE = "M333YK47"
BODY = {
    "vehicle_id": VEHICLE,
    "session_id": "S-0005",
    "anomaly_type": "F08",
    "conclusion": "Дизельная топливоподача",
    "urgency": "medium",
    "operations": ["Проверить форсунки"],
    "spare_parts": [],
    "references": [{"manual": "ЯМЗ-236М2", "pdf_page": 12}],
}


def ml(session_id: str, status: str = "anomaly") -> dict:
    return {"vehicle_id": VEHICLE, "session_id": session_id, "status": status}


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'tickets.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


@pytest.fixture
def session(db):
    created = create_session(db, VEHICLE)
    add_check(db, created, ml("S-0005"), stored("S11"))
    return created


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_draft_is_created_with_empty_confirmations(db, session):
    draft = save_draft(db, session, {"urgency": "medium"})

    assert draft.fields == {"urgency": "medium"}
    assert draft.first_confirmed_at is None and draft.second_confirmed_at is None
    assert get_draft(db, session).id == draft.id


def test_update_replaces_fields_whole_and_resets_both_confirmations(db, session):
    save_draft(db, session, {"urgency": "medium", "operations": ["a"]})
    confirm_draft(db, session)
    confirm_draft(db, session)

    draft = save_draft(db, session, {"urgency": "high"})

    assert count(db, Draft) == 1
    assert draft.fields == {"urgency": "high"}
    assert draft.first_confirmed_at is None and draft.second_confirmed_at is None


def test_two_confirmations_are_recorded_in_order(db, session):
    save_draft(db, session, {})

    first = confirm_draft(db, session).first_confirmed_at
    assert first is not None and confirm_draft(db, session).second_confirmed_at is not None
    draft = confirm_draft(db, session)

    assert draft.first_confirmed_at == first


def test_confirming_without_draft_fails(db, session):
    with pytest.raises(DraftMissingError):
        confirm_draft(db, session)


def test_no_valid_check_blocks_draft_and_ticket(db):
    session = create_session(db, VEHICLE)
    add_check(db, session, ml("S-0001", "check_failed"), None)

    with pytest.raises(NoValidCheckError):
        save_draft(db, session, {})
    with pytest.raises(NoValidCheckError):
        save_ticket(db, session, "TKT-1", BODY)

    assert count(db, Draft) == 0 and count(db, Ticket) == 0
    assert session.status is SessionStatus.ACTIVE


def test_ticket_is_saved_with_check_and_body_and_closes_session(db, session):
    add_check(db, session, ml("S-0006", "check_failed"), None)

    save_ticket(db, session, "TKT-1", BODY)

    db.expire_all()
    saved = db.scalar(select(Ticket))
    assert saved.ticket_id == "TKT-1"
    assert saved.anomaly_type == "F08"
    assert saved.body == BODY
    assert saved.created_at.tzinfo is not None
    assert session.status is SessionStatus.COMPLETED
    assert session.end_reason is EndReason.TICKET


def test_ticket_points_to_last_valid_check(db, session):
    add_check(db, session, ml("S-0006", "check_failed"), None)

    save_ticket(db, session, "TKT-1", BODY)

    check = db.get(Check, db.scalar(select(Ticket)).check_id)
    assert check.ml_session_id == "S-0005"


def test_second_ticket_in_session_is_rejected(db, session):
    save_ticket(db, session, "TKT-1", BODY)

    with pytest.raises(SessionClosedError):
        save_ticket(db, session, "TKT-2", BODY)

    assert count(db, Ticket) == 1


def test_draft_changes_are_rejected_after_ticket(db, session):
    save_draft(db, session, {})
    save_ticket(db, session, "TKT-1", BODY)

    with pytest.raises(SessionClosedError):
        save_draft(db, session, {"urgency": "low"})
    with pytest.raises(SessionClosedError):
        confirm_draft(db, session)


def test_toir_failure_keeps_draft_and_confirmations_and_allows_retry(db, session):
    save_draft(db, session, {"urgency": "medium"})
    confirm_draft(db, session)
    confirm_draft(db, session)

    # Отправка в ТОиР упала: save_ticket не вызывается, ничего не меняется
    draft = get_draft(db, session)
    assert draft.first_confirmed_at and draft.second_confirmed_at
    assert count(db, Ticket) == 0 and session.status is SessionStatus.ACTIVE

    save_ticket(db, session, "TKT-1", BODY)

    assert count(db, Ticket) == 1


def test_failed_save_leaves_session_active_and_draft_intact(db, session):
    save_draft(db, session, {"urgency": "medium"})
    confirm_draft(db, session)

    with pytest.raises(ValueError, match="anomaly_type"):
        save_ticket(db, session, "TKT-1", {"urgency": "medium"})

    assert count(db, Ticket) == 0
    assert session.status is SessionStatus.ACTIVE
    assert get_draft(db, session).first_confirmed_at is not None


def test_duplicate_ticket_id_rolls_back_and_keeps_session_active(db, session):
    save_ticket(db, session, "TKT-1", BODY)
    other = create_session(db, "P456AT178")
    add_check(db, other, {**ml("S-0001"), "vehicle_id": "P456AT178"}, stored("S11"))

    with pytest.raises(IntegrityError):
        save_ticket(db, other, "TKT-1", BODY)

    assert other.status is SessionStatus.ACTIVE
    assert count(db, Ticket) == 1
