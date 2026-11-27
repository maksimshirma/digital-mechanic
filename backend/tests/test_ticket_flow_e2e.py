import asyncio
import json
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest
import yaml
from fastapi import APIRouter, FastAPI
from sqlalchemy import func, select

from app.adapters.result import Ok
from app.agent.api import router as agent_router
from app.agent.quantities import UnitTable
from app.agent.search import Passage
from app.config.agent import AgentConfig
from app.config.loader import CONFIG_DIR
from app.config.texts import load_texts
from app.config.units import UnitsConfig
from app.db.bootstrap import prepare_database
from app.db.models import Document, DocumentCitation, DocumentStatus, Ticket
from app.db.search import get_journal, parse_session_id
from app.db.sessions import create_session
from app.tickets.api import router as tickets_router
from tests.agent_fixtures import (
    CAR,
    ENGINE,
    LIMITS,
    TICKET_TEMPLATE,
    FakeSearch,
    ScriptedLlm,
    add_stand_photo,
    button_script,
    calls,
    make_adapters,
    say,
    tool_call,
)
from tests.spend_fixtures import make_ledger
from tests.test_ticket_send import FakeToir

TEXTS, _ = load_texts()
UNITS = UnitTable(
    UnitsConfig.model_validate(
        yaml.safe_load((CONFIG_DIR / "units.yaml").read_text(encoding="utf-8"))
    )
)
FRAGMENT = "Давление масла на холостом ходу не менее 0.5 MPa."
DRAFT = calls(
    tool_call(
        "d1",
        "prepare_ticket_draft",
        conclusion="Жёсткая работа форсунок",
        operations=["Проверить форсунки"],
        references=[{"manual": "ЯМЗ-236М2", "pdf_page": 12}],
    )
)


@pytest.fixture
def env(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'e2e.db'}", Decimal("1"))
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(agent_router)
    holder.include_router(tickets_router)
    app.include_router(holder)
    state = app.state
    state.session_factory = factory
    state.texts = TEXTS
    state.scenario_engine = ENGINE
    state.agent_config = AgentConfig(max_steps=6, language="ru")
    state.ticket_template = TICKET_TEMPLATE
    state.unit_table = UNITS
    state.journal_secrets = []
    state.limits = LIMITS
    state.ledger = make_ledger(factory)
    state.manual_search = FakeSearch([Passage("ЯМЗ-236М2", 12, FRAGMENT)])
    state.adapters = replace(make_adapters(), toir=FakeToir(Ok("TKT-0001")))
    with factory() as db:
        db.add(
            Document(
                id="doc-0",
                title="ЯМЗ-236М2",
                file_path="manuals/a.pdf",
                engine_models=["ЯМЗ-236М2"],
                file_hash="h",
                status=DocumentStatus.READY,
            )
        )
        session = create_session(db, CAR)
        add_stand_photo(db, session, tmp_path / "uploads")
        public_id = session.public_id
        db.commit()
    yield app, state, factory, public_id
    engine.dispose()


def call(app, method: str, path: str, **kwargs):
    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(go())


def journal(factory, public_id) -> list[dict]:
    with factory() as db:
        return [s.content for s in get_journal(db, parse_session_id(public_id))]


def stream_events(response) -> dict:
    events = {}
    for chunk in response.text.strip().split("\n\n"):
        head, data = chunk.split("\n", 1)
        events[head.removeprefix("event: ")] = json.loads(data.removeprefix("data: "))
    return events


def run_button(app, state, public_id, *replies):
    state.llm = ScriptedLlm(*button_script(), *replies)
    return stream_events(
        call(app, "POST", f"/api/sessions/{public_id}/agent/stream", json={"kind": "button"})
    )


def test_full_flow_button_to_ticket_with_the_real_journal(env):
    app, state, factory, sid = env

    verdict_event = run_button(app, state, sid, DRAFT)["text"]
    assert verdict_event["verdict"]["ticket"]["offer"] is True
    assert verdict_event["verdict"]["ticket"]["draft_ready"] is True

    assert call(app, "GET", f"/api/sessions/{sid}/draft").status_code == 404
    assert call(app, "POST", f"/api/sessions/{sid}/draft/confirm").status_code == 200
    edited = call(app, "PATCH", f"/api/sessions/{sid}/draft", json={"urgency": "high"})
    assert edited.json()["fields"]["urgency"] == "high"

    sent = call(app, "POST", f"/api/sessions/{sid}/ticket")

    assert sent.status_code == 201 and sent.json()["ticket_id"] == "TKT-0001"
    body = state.adapters.toir.bodies[0]
    assert body["urgency"] == "high" and body["spare_parts"] == []
    entries = journal(factory, sid)
    assert [e["kind"] for e in entries if e["kind"] == "alert"] == []
    services = [e["service"] for e in entries if e["kind"] == "service"]
    assert services == ["ml", "toir"]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == 1
        assert db.scalar(select(DocumentCitation.document_id)) == "doc-0"


def test_search_observation_in_the_journal_feeds_the_send_hook(env):
    app, state, factory, sid = env
    run_button(app, state, sid, DRAFT)
    call(app, "POST", f"/api/sessions/{sid}/draft/confirm")
    call(
        app,
        "PATCH",
        f"/api/sessions/{sid}/draft",
        json={"conclusion": "Жёсткая работа форсунок"},
    )
    with factory() as db:
        from app.db.models import Draft

        draft = db.scalar(select(Draft))
        draft.fields = {**draft.fields, "references": [{"manual": "ЯМЗ-236М2", "pdf_page": 77}]}
        db.commit()

    refused = call(app, "POST", f"/api/sessions/{sid}/ticket")

    assert refused.status_code == 422
    assert [r["code"] for r in refused.json()["reasons"]] == ["reference_not_found"]
    assert state.adapters.toir.bodies == []
    alerts = [e for e in journal(factory, sid) if e["kind"] == "alert"]
    assert [a["type"] for a in alerts] == ["hook_denied"]
    assert "reference_not_found" in alerts[0]["text"]


def test_toir_call_is_journaled_even_when_it_fails(env):
    app, state, factory, sid = env
    from app.adapters.result import Failure, FailureScenario

    state.adapters = replace(
        make_adapters(),
        toir=FakeToir(Failure(FailureScenario.TOIR_FAILED, "unavailable", {"status_code": 503})),
    )
    run_button(app, state, sid, DRAFT)
    call(app, "POST", f"/api/sessions/{sid}/draft/confirm")

    response = call(app, "POST", f"/api/sessions/{sid}/ticket")

    assert response.status_code == 502
    toir_calls = [e for e in journal(factory, sid) if e.get("service") == "toir"]
    assert len(toir_calls) == 1 and toir_calls[0]["outcome"] == "error"


def test_verdict_hook_regeneration_and_extra_steps_are_in_the_journal(env):
    app, state, factory, sid = env
    wrong = json.dumps(
        {
            "signs": ["Жёсткая работа"],
            "causes": [],
            "risks": [],
            "usage": [],
            "repair": ["Давление не менее 0,9 МПа"],
            "sources": [{"document": "ЯМЗ-236М2", "page": 12}],
            "limitations": [],
        },
        ensure_ascii=False,
    )
    state.llm = ScriptedLlm(*button_script(wrong), say(wrong), DRAFT)

    events = stream_events(
        call(app, "POST", f"/api/sessions/{sid}/agent/stream", json={"kind": "button"})
    )

    verdict = events["text"]["verdict"]
    assert verdict["agent"]["repair"] == [TEXTS["hook.insufficient"]]
    entries = journal(factory, sid)
    alerts = [e["text"] for e in entries if e["kind"] == "alert"]
    assert len(alerts) == 2 and alerts[0].startswith("Вердикт не прошёл хук")
    outcomes = [e["outcome"] for e in entries if e["kind"] == "step"]
    assert outcomes.count("answer") == 1 and outcomes.count("repair") == 1
    assert outcomes[-1] == "tool_calls"  # дозапрос черновика после вердикта


def test_chat_answer_checked_by_the_hook_writes_alert_to_the_journal(env):
    app, state, factory, sid = env
    run_button(app, state, sid, DRAFT)
    bad = "ЯМЗ-236М2, стр. 99: давление не менее 0,5 МПа"
    state.llm = ScriptedLlm(
        calls(tool_call("q1", "search_manual", query="давление")), say(bad), say(bad)
    )

    events = stream_events(
        call(
            app,
            "POST",
            f"/api/sessions/{sid}/agent/stream",
            json={"kind": "chat", "text": "Какое давление?", "history": []},
        )
    )

    assert events["text"]["text"] == TEXTS["hook.insufficient"]
    alerts = [e["type"] for e in journal(factory, sid) if e["kind"] == "alert"]
    assert alerts.count("hook_denied") == 2
