from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.models import EndReason
from app.db.sessions import complete_session, create_session
from app.db.tickets import save_draft
from app.tickets.api import router
from tests.rules_fixtures import stored

VEHICLE = "M333YK47"
OFFER = replace(stored("S11"), ticket="offer", urgency="medium")
FIELDS = {
    "vehicle_id": VEHICLE,
    "anomaly_type": "F08",
    "conclusion": "Жёсткая работа",
    "urgency": "medium",
    "operations": ["Проверить форсунки"],
    "spare_parts": [],
    "references": [{"manual": "ЯМЗ-236М2", "pdf_page": 12}],
}


@pytest.fixture
def env(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'api.db'}", Decimal("1"))
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(router)
    app.include_router(holder)
    app.state.session_factory = factory
    with factory() as db:
        session = create_session(db, VEHICLE)
        add_check(
            db,
            session,
            {"vehicle_id": VEHICLE, "session_id": "S-0005", "status": "anomaly"},
            OFFER,
        )
        public_id = session.public_id
    yield TestClient(app), factory, public_id
    engine.dispose()


def make_draft(factory, public_id):
    from app.db.models import DiagnosticSession
    from app.db.search import parse_session_id

    with factory() as db:
        save_draft(db, db.get(DiagnosticSession, parse_session_id(public_id)), dict(FIELDS))


def test_draft_is_hidden_until_first_confirmation(env):
    client, factory, sid = env
    assert client.get(f"/api/sessions/{sid}/draft").status_code == 404
    make_draft(factory, sid)

    assert client.get(f"/api/sessions/{sid}/draft").status_code == 404

    confirmed = client.post(f"/api/sessions/{sid}/draft/confirm")
    assert confirmed.status_code == 200
    body = client.get(f"/api/sessions/{sid}/draft").json()
    assert body == confirmed.json()
    assert body["fields"]["conclusion"] == "Жёсткая работа"
    assert body["first_confirmed"] is True and body["second_confirmed"] is False


def test_confirm_twice_is_the_first_confirmation_only(env):
    client, factory, sid = env
    make_draft(factory, sid)

    client.post(f"/api/sessions/{sid}/draft/confirm")
    again = client.post(f"/api/sessions/{sid}/draft/confirm")

    assert again.status_code == 200
    assert again.json()["second_confirmed"] is False


def test_confirm_without_draft_is_404(env):
    client, _factory, sid = env

    assert client.post(f"/api/sessions/{sid}/draft/confirm").status_code == 404


def test_patch_before_first_confirmation_is_409(env):
    client, factory, sid = env
    make_draft(factory, sid)

    response = client.patch(f"/api/sessions/{sid}/draft", json={"urgency": "high"})

    assert response.status_code == 409


def test_patch_changes_allowed_fields_and_keeps_confirmation(env):
    client, factory, sid = env
    make_draft(factory, sid)
    client.post(f"/api/sessions/{sid}/draft/confirm")

    response = client.patch(
        f"/api/sessions/{sid}/draft",
        json={"urgency": "high", "operations": ["Заменить форсунки"], "conclusion": "Новое"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["fields"]["urgency"] == "high"
    assert body["fields"]["operations"] == ["Заменить форсунки"]
    assert body["fields"]["conclusion"] == "Новое"
    assert body["fields"]["references"] == FIELDS["references"]
    assert body["first_confirmed"] is True


def test_patch_partial_leaves_other_fields(env):
    client, factory, sid = env
    make_draft(factory, sid)
    client.post(f"/api/sessions/{sid}/draft/confirm")

    body = client.patch(f"/api/sessions/{sid}/draft", json={"urgency": "low"}).json()

    assert body["fields"]["urgency"] == "low"
    assert body["fields"]["conclusion"] == "Жёсткая работа"


@pytest.mark.parametrize("payload", [{"references": []}, {"anomaly_type": "F01"}, {}])
def test_patch_rejects_references_other_fields_and_empty_body(env, payload):
    client, factory, sid = env
    make_draft(factory, sid)
    client.post(f"/api/sessions/{sid}/draft/confirm")

    assert client.patch(f"/api/sessions/{sid}/draft", json=payload).status_code == 422


def test_unknown_session_is_404(env):
    client, _factory, _sid = env

    assert client.get("/api/sessions/DS-999999/draft").status_code == 404
    assert client.post("/api/sessions/DS-999999/draft/confirm").status_code == 404
    assert client.patch("/api/sessions/DS-999999/draft", json={"urgency": "low"}).status_code == 404


def test_completed_session_is_409_for_confirm_and_patch(env):
    client, factory, sid = env
    make_draft(factory, sid)
    client.post(f"/api/sessions/{sid}/draft/confirm")
    with factory() as db:
        from app.db.models import DiagnosticSession
        from app.db.search import parse_session_id

        complete_session(db, db.get(DiagnosticSession, parse_session_id(sid)), EndReason.TICKET)

    assert client.post(f"/api/sessions/{sid}/draft/confirm").status_code == 409
    assert client.patch(f"/api/sessions/{sid}/draft", json={"urgency": "low"}).status_code == 409


def test_router_is_mounted_in_the_app():
    from app.main import app

    paths = app.openapi()["paths"]
    assert {"get", "patch"} <= set(paths["/api/sessions/{session_id}/draft"])
    assert "post" in paths["/api/sessions/{session_id}/draft/confirm"]
