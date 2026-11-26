from decimal import Decimal

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.access.guard import require_access
from app.access.tokens import Role
from app.db.bootstrap import prepare_database
from app.db.sessions import create_session
from app.journal.api import router
from app.journal.recorder import JournalRecorder
from tests.agent_fixtures import CAR, LIMITS

SECRET = "demo-code"


@pytest.fixture
def api(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'api.db'}", Decimal("1"))
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(router)
    app.include_router(holder)
    app.state.session_factory = factory
    app.dependency_overrides[require_access] = lambda: Role.CHIEF
    with factory() as db:
        session = create_session(db, CAR)
        number, public_id = session.id, session.public_id
    yield TestClient(app), JournalRecorder(factory, number, [SECRET], LIMITS), public_id
    engine.dispose()


def test_journal_returns_all_entries_by_position(api):
    client, recorder, session_id = api
    recorder.record("step", {"outcome": "tool_calls"})
    recorder.record("service", {"service": "ml", "outcome": "ok"})
    recorder.record("alert", {"type": "repeat", "text": "повтор", "step": 1})
    recorder.record("step", {"outcome": "answer"})

    response = client.get(f"/api/sessions/{session_id}/journal")

    assert response.status_code == 200
    entries = response.json()
    assert [entry["position"] for entry in entries] == [1, 2, 3, 4]
    assert [entry["kind"] for entry in entries] == ["step", "service", "alert", "step"]
    assert entries[2]["type"] == "repeat"


def test_id_is_accepted_in_any_case_and_padding(api):
    client, recorder, _ = api
    recorder.record("step", {"outcome": "answer"})

    assert len(client.get("/api/sessions/ds-1/journal").json()) == 1


def test_secret_is_not_in_response(api):
    client, recorder, session_id = api
    recorder.record("step", {"thought": f"код {SECRET}"})

    response = client.get(f"/api/sessions/{session_id}/journal")

    assert SECRET not in response.text
    assert "***" in response.text


def test_empty_journal_of_existing_session_is_empty_list(api):
    client, _, session_id = api

    assert client.get(f"/api/sessions/{session_id}/journal").json() == []


@pytest.mark.parametrize("session_id", ["DS-000099", "garbage", "S-0005"])
def test_unknown_session_is_404(api, session_id):
    client, _, _ = api

    assert client.get(f"/api/sessions/{session_id}/journal").status_code == 404
