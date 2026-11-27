import json
from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.agent.api import router as agent_router
from app.config.agent import AgentConfig
from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.models import DiagnosticSession, EndReason
from app.db.search import parse_session_id
from app.db.sessions import complete_session, create_session
from app.db.tickets import confirm_draft, get_draft, save_draft
from app.tickets.api import router as tickets_router
from tests.agent_fixtures import (
    CAR,
    ENGINE,
    LIMITS,
    TICKET_TEMPLATE,
    FakeSearch,
    ScriptedLlm,
    calls,
    make_adapters,
    say,
    tool_call,
)
from tests.rules_fixtures import stored
from tests.spend_fixtures import make_ledger

TEXTS, _ = load_texts()
OFFER = replace(stored("S11"), ticket="offer", urgency="medium")
OLD = {
    "vehicle_id": CAR,
    "session_id": "S-0005",
    "anomaly_type": "F08",
    "conclusion": "Старое заключение",
    "urgency": "medium",
    "operations": ["Проверить форсунки"],
    "spare_parts": [],
    "references": [{"manual": "ЯМЗ-236М2", "pdf_page": 12}],
}
NEW_DRAFT = calls(
    tool_call(
        "r1",
        "prepare_ticket_draft",
        conclusion="Новое заключение",
        operations=["Заменить форсунки"],
        references=[{"manual": "ЯМЗ-236М2", "pdf_page": 13}],
    )
)


def events(response) -> list[tuple[str, dict]]:
    parsed = []
    for chunk in response.text.strip().split("\n\n"):
        head, data = chunk.split("\n", 1)
        parsed.append((head.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return parsed


@pytest.fixture
def env(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'rb.db'}", Decimal("1"))
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(agent_router)
    holder.include_router(tickets_router)
    app.include_router(holder)
    state = app.state
    state.session_factory = factory
    state.adapters = make_adapters()
    state.scenario_engine = ENGINE
    state.texts = TEXTS
    state.agent_config = AgentConfig(max_steps=6, language="ru")
    state.ticket_template = TICKET_TEMPLATE
    state.journal_secrets = []
    state.ledger = make_ledger(factory)
    state.limits = LIMITS
    state.manual_search = FakeSearch()
    state.llm = ScriptedLlm(NEW_DRAFT, say("Черновик пересобран"))
    with factory() as db:
        session = create_session(db, CAR)
        add_check(
            db,
            session,
            {"vehicle_id": CAR, "session_id": "S-0005", "status": "anomaly", "anomaly_type": "F08"},
            OFFER,
        )
        public_id = session.public_id
    yield TestClient(app), state, factory, public_id
    engine.dispose()


def session_of(db, public_id) -> DiagnosticSession:
    return db.get(DiagnosticSession, parse_session_id(public_id))


def old_confirmed_draft(factory, public_id):
    with factory() as db:
        session = session_of(db, public_id)
        save_draft(db, session, dict(OLD))
        confirm_draft(db, session)
        confirm_draft(db, session)


def test_rebuild_streams_statuses_then_text_and_ticket_block(env):
    client, _state, factory, sid = env
    old_confirmed_draft(factory, sid)

    response = client.post(f"/api/sessions/{sid}/draft/rebuild")

    assert response.status_code == 200
    kinds = [kind for kind, _ in events(response)]
    assert kinds[0] == "status" and kinds[-2:] == ["text", "done"]
    text = dict(events(response)[-2:])["text"]
    assert text["text"] == "Черновик пересобран"
    assert text["ticket"]["offer"] is True and text["ticket"]["draft_ready"] is True


def test_rebuild_replaces_the_draft_and_resets_both_confirmations(env):
    client, _state, factory, sid = env
    old_confirmed_draft(factory, sid)

    client.post(f"/api/sessions/{sid}/draft/rebuild")

    with factory() as db:
        draft = get_draft(db, session_of(db, sid))
        assert draft.fields["conclusion"] == "Новое заключение"
        assert draft.fields["operations"] == ["Заменить форсунки"]
        assert draft.first_confirmed_at is None and draft.second_confirmed_at is None


def test_rebuild_goes_through_the_agent_with_rebuild_message(env):
    client, state, factory, sid = env
    old_confirmed_draft(factory, sid)

    client.post(f"/api/sessions/{sid}/draft/rebuild")

    first_request = state.llm.requests[0][0]
    assert first_request[-1]["content"] == TEXTS["agent.rebuild_message"]
    assert "prepare_ticket_draft" in [t["function"]["name"] for t in state.llm.requests[0][1]]


def test_confirmations_are_reset_even_if_the_model_does_not_prepare_a_draft(env):
    client, state, factory, sid = env
    state.llm = ScriptedLlm(say("Не получилось"))
    old_confirmed_draft(factory, sid)

    response = client.post(f"/api/sessions/{sid}/draft/rebuild")

    with factory() as db:
        draft = get_draft(db, session_of(db, sid))
        assert draft.fields["conclusion"] == "Старое заключение"
        assert draft.first_confirmed_at is None and draft.second_confirmed_at is None
    assert dict(events(response))["text"]["ticket"]["draft_ready"] is True


def test_rebuild_without_draft_prepares_one(env):
    client, _state, factory, sid = env

    response = client.post(f"/api/sessions/{sid}/draft/rebuild")

    with factory() as db:
        assert get_draft(db, session_of(db, sid)).fields["conclusion"] == "Новое заключение"
    assert dict(events(response))["text"]["ticket"]["draft_ready"] is True


def test_unknown_session_is_404(env):
    client, _state, _factory, _sid = env

    assert client.post("/api/sessions/DS-999999/draft/rebuild").status_code == 404


def test_scenario_without_ticket_is_409_and_agent_is_not_called(env):
    client, state, factory, sid = env
    with factory() as db:
        add_check(
            db,
            session_of(db, sid),
            {"vehicle_id": CAR, "session_id": "S-6", "status": "anomaly", "anomaly_type": "F08"},
            stored("S14"),
        )

    response = client.post(f"/api/sessions/{sid}/draft/rebuild")

    assert response.status_code == 409
    assert response.json()["detail"] == "По этой проверке заявка не предусмотрена"
    assert state.llm.requests == []


def test_completed_session_is_409(env):
    client, _state, factory, sid = env
    with factory() as db:
        complete_session(db, session_of(db, sid), EndReason.TICKET)

    assert client.post(f"/api/sessions/{sid}/draft/rebuild").status_code == 409
