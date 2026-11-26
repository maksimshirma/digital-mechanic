from decimal import Decimal

import pytest
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from app.access.guard import require_access
from app.access.tokens import Role
from app.db.bootstrap import prepare_database
from app.db.sessions import create_session
from app.journal.cost_api import router
from app.journal.metrics import load_journals, summarize
from app.journal.recorder import JournalRecorder
from tests.agent_fixtures import CAR, LIMITS


def role_from_header(request: Request) -> Role:
    role = request.headers.get("x-role")
    if role is None:
        raise HTTPException(401, "Нужен код доступа")
    return Role(role)


@pytest.fixture
def api(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'cost.db'}", Decimal("1"))
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(router)
    app.include_router(holder)
    app.state.session_factory = factory
    app.dependency_overrides[require_access] = role_from_header
    for price in ("0.02", "0.04"):
        with factory() as db:
            number = create_session(db, CAR).id
        recorder = JournalRecorder(factory, number, [], LIMITS)
        tokens = {"input": 100, "cached": 25}
        recorder.record("step", {"outcome": "answer", "tokens": tokens}, Decimal(price))
    yield app, TestClient(app), factory
    engine.dispose()


def test_chief_gets_summary_equal_to_the_metrics_calculation(api):
    app, client, factory = api

    response = client.get("/api/cost/summary", headers={"x-role": "chief"})

    assert response.status_code == 200
    with factory() as db:
        expected = summarize(load_journals(db))
    assert response.json() == {
        "sessions": expected.sessions,
        "answers": expected.answers,
        "avg_session_cost": float(expected.avg_session_cost),
        "avg_answer_cost": float(expected.avg_answer_cost),
        "cached_share": expected.cached_share,
    }
    assert response.json()["sessions"] == 2
    assert response.json()["avg_session_cost"] == pytest.approx(0.03)
    assert response.json()["cached_share"] == pytest.approx(0.25)


def test_mechanic_gets_403(api):
    _, client, _ = api

    assert client.get("/api/cost/summary", headers={"x-role": "mechanic"}).status_code == 403


def test_without_access_nobody_gets_the_summary(api):
    _, client, _ = api

    assert client.get("/api/cost/summary").status_code == 401
