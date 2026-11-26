from datetime import UTC
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.db.bootstrap import DEFAULT_SUBSCRIBER_ID, prepare_database
from app.db.models import DiagnosticSession, EndReason, SessionSource, SessionStatus
from app.db.sessions import (
    SessionClosedError,
    complete_session,
    create_session,
    require_active,
)


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'sessions.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


def test_new_session_is_active_live_of_default_subscriber(db):
    created = create_session(db, "M333YK47")

    assert created.status is SessionStatus.ACTIVE
    assert created.source is SessionSource.LIVE
    assert created.vehicle_id == "M333YK47"
    assert created.subscriber_id == DEFAULT_SUBSCRIBER_ID
    assert created.end_reason is None and created.completed_at is None
    assert created.created_at.tzinfo is not None
    assert created.public_id == "DS-000001"


def test_session_without_checks_is_valid(db):
    created = create_session(db, "M333YK47")

    db.expire_all()
    assert db.get(DiagnosticSession, created.id).status is SessionStatus.ACTIVE


def test_new_session_supersedes_previous_active_one_of_the_same_vehicle(db):
    first = create_session(db, "M333YK47")

    second = create_session(db, "M333YK47")

    db.refresh(first)
    assert first.status is SessionStatus.COMPLETED
    assert first.end_reason is EndReason.SUPERSEDED
    assert first.completed_at.tzinfo is UTC
    assert second.status is SessionStatus.ACTIVE


def test_new_session_does_not_touch_other_vehicles(db):
    other = create_session(db, "P456AT178")

    create_session(db, "M333YK47")

    db.refresh(other)
    assert other.status is SessionStatus.ACTIVE


def test_vehicle_has_at_most_one_active_session(db):
    for _ in range(3):
        create_session(db, "M333YK47")

    active = db.scalars(
        select(DiagnosticSession).where(DiagnosticSession.status == SessionStatus.ACTIVE)
    ).all()
    assert len(active) == 1


def test_manual_completion(db):
    created = create_session(db, "M333YK47")

    complete_session(db, created)

    assert created.status is SessionStatus.COMPLETED
    assert created.end_reason is EndReason.MANUAL
    assert created.completed_at is not None


def test_completion_by_ticket_reason(db):
    created = create_session(db, "M333YK47")

    complete_session(db, created, EndReason.TICKET)

    assert created.end_reason is EndReason.TICKET


def test_completed_session_rejects_writes_and_second_completion(db):
    created = create_session(db, "M333YK47")
    complete_session(db, created)

    with pytest.raises(SessionClosedError, match="DS-000001"):
        require_active(created)
    with pytest.raises(SessionClosedError):
        complete_session(db, created)
    assert created.end_reason is EndReason.MANUAL


def test_superseded_session_rejects_writes(db):
    first = create_session(db, "M333YK47")
    create_session(db, "M333YK47")

    with pytest.raises(SessionClosedError):
        require_active(first)
