import io
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.db.base import Base
from app.db.engine import make_engine, make_session_factory
from app.db.migrate import alembic_config, upgrade_to_head
from app.db.models import (
    Check,
    DiagnosticSession,
    Document,
    DocumentCitation,
    DocumentStatus,
    Draft,
    EndReason,
    Photo,
    PhotoKind,
    SessionSource,
    SessionStatus,
    StubProgress,
    Subscriber,
    Ticket,
    format_session_id,
)

EXPECTED_TABLES = {
    "subscribers",
    "sessions",
    "checks",
    "journal_steps",
    "drafts",
    "tickets",
    "photos",
    "stub_progress",
    "documents",
    "document_citations",
}


@pytest.fixture
def engine(tmp_path):
    url = f"sqlite:///{tmp_path / 'models.db'}"
    upgrade_to_head(url)
    engine = make_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with make_session_factory(engine)() as session:
        session.add(Subscriber(id="default", limit_usd=Decimal("1.00")))
        session.commit()
        yield session


def new_session(db) -> DiagnosticSession:
    session = DiagnosticSession(vehicle_id="M333YK47", subscriber_id="default")
    db.add(session)
    db.commit()
    return session


def test_migration_creates_all_tables(engine):
    assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())


def test_migration_matches_models(engine):
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)

    assert diff == []


def test_postgresql_sql_is_generated_offline():
    config = alembic_config("postgresql://user:pass@localhost/db")
    config.output_buffer = io.StringIO()

    command.upgrade(config, "head", sql=True)

    sql = config.output_buffer.getvalue()
    for table in EXPECTED_TABLES:
        assert f"CREATE TABLE {table}" in sql
    assert "JSON" in sql


def test_session_id_is_number_with_ds_representation(db):
    first, second = new_session(db), new_session(db)

    assert (first.id, second.id) == (1, 2)
    assert first.public_id == "DS-000001"
    assert format_session_id(1234567) == "DS-1234567"


def test_session_defaults(db):
    session = new_session(db)

    assert session.status is SessionStatus.ACTIVE
    assert session.source is SessionSource.LIVE
    assert session.end_reason is None
    assert session.completed_at is None


def test_end_reason_and_source_values_are_stored_as_strings(db, engine):
    session = new_session(db)
    session.status = SessionStatus.COMPLETED
    session.end_reason = EndReason.SUPERSEDED
    db.commit()

    with engine.connect() as connection:
        row = connection.exec_driver_sql("SELECT status, end_reason, source FROM sessions").one()
    assert row == ("completed", "superseded", "live")


def test_time_is_stored_in_utc_and_returned_with_timezone(db, engine):
    session = new_session(db)
    moscow = timezone(timedelta(hours=3))
    db.add(
        Check(
            session_id=session.id,
            ml_session_id="S-0001",
            ml_response={"status": "normal"},
            checked_at=datetime(2026, 10, 17, 17, 20, tzinfo=moscow),
        )
    )
    db.commit()

    with engine.connect() as connection:
        raw = connection.exec_driver_sql("SELECT checked_at FROM checks").scalar_one()
    assert raw.startswith("2026-10-17 14:20")
    db.expire_all()
    checked_at = db.query(Check).one().checked_at
    assert checked_at == datetime(2026, 10, 17, 14, 20, tzinfo=UTC)
    assert checked_at.utcoffset() == timedelta(0)


def test_naive_time_is_rejected(db):
    session = new_session(db)
    db.add(
        Check(
            session_id=session.id,
            ml_session_id="S-0001",
            ml_response={},
            checked_at=datetime(2026, 10, 17, 17, 20),
        )
    )

    with pytest.raises(Exception, match="без таймзоны"):
        db.commit()


def test_json_columns_round_trip(db):
    session = new_session(db)
    response = {"status": "anomaly", "anomaly_type": "F08", "description": "Жёсткая работа"}
    db.add(Check(session_id=session.id, ml_session_id="S-0005", ml_response=response))
    db.add(Draft(session_id=session.id, fields={"urgency": "medium", "operations": ["a"]}))
    db.commit()
    db.expire_all()

    assert db.query(Check).one().ml_response == response
    draft = db.query(Draft).one()
    assert draft.fields["operations"] == ["a"]
    assert draft.first_confirmed_at is None and draft.second_confirmed_at is None


def test_one_draft_and_one_ticket_per_session(db):
    session = new_session(db)
    check = Check(session_id=session.id, ml_session_id="S-0005", ml_response={})
    db.add_all([check, Draft(session_id=session.id, fields={})])
    db.commit()
    db.add(
        Ticket(
            ticket_id="T-1", session_id=session.id, check_id=check.id, anomaly_type="F08", body={}
        )
    )
    db.commit()

    db.add(Draft(session_id=session.id, fields={}))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(
        Ticket(
            ticket_id="T-2", session_id=session.id, check_id=check.id, anomaly_type="F08", body={}
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()


def test_foreign_keys_are_enforced(db):
    db.add(Photo(session_id=999, kind=PhotoKind.STAND, path="x.jpg"))

    with pytest.raises(IntegrityError):
        db.commit()


def test_stub_progress_flag_defaults_to_not_played(db):
    db.add(StubProgress(vehicle_id="M333YK47"))
    db.commit()

    assert db.get(StubProgress, "M333YK47").last_check_played is False


def test_subscriber_limit_round_trips(db):
    assert db.get(Subscriber, "default").limit_usd == Decimal("1.000000")


def test_document_and_citation_roundtrip(db):
    session = new_session(db)
    db.add(
        Document(
            id="d1",
            title="ЯМЗ-236М2 РЭ",
            file_path="manuals/a.pdf",
            engine_models=["ЯМЗ-236М2"],
            file_hash="abc",
        )
    )
    db.flush()
    db.add(DocumentCitation(document_id="d1", session_id=session.id))
    db.commit()
    stored = db.get(Document, "d1")
    assert stored.status is DocumentStatus.PROCESSING
    assert stored.archived is False and stored.is_starter is False
    assert stored.engine_models == ["ЯМЗ-236М2"]
    db.add(DocumentCitation(document_id="d1", session_id=session.id))
    with pytest.raises(IntegrityError):
        db.commit()
