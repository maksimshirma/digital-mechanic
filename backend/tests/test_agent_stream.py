import asyncio
import json
from decimal import Decimal

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agent.api import router
from app.agent.loop import AgentResult
from app.agent.stream import stream_events
from app.config.agent import AgentConfig
from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from app.db.models import Check, DiagnosticSession, SessionStatus
from app.db.search import get_journal, parse_session_id
from app.db.sessions import complete_session, create_session
from app.llm.client import LlmUnavailable
from app.llm.types import LlmError
from tests.agent_fixtures import (
    CAR,
    ENGINE,
    LIMITS,
    TICKET_TEMPLATE,
    FakeSearch,
    ScriptedLlm,
    add_stand_photo,
    button_script,
    make_adapters,
    say,
)
from tests.spend_fixtures import make_ledger

TEXTS, _ = load_texts()
INTERRUPTED = TEXTS["agent.stream_interrupted"]


def collect(run) -> list[tuple[str, dict]]:
    async def go():
        return [chunk async for chunk in stream_events(run, INTERRUPTED)]

    return [parse_event(chunk) for chunk in asyncio.run(go())]


def parse_event(chunk: str) -> tuple[str, dict]:
    head, data = chunk.strip().split("\n", 1)
    return head.removeprefix("event: "), json.loads(data.removeprefix("data: "))


def test_statuses_come_before_text_and_done_closes_the_stream():
    async def run(emit):
        await emit("status", {"step": 1})
        await emit("status", {"tool": "run_diagnostics"})
        await emit("status", {"step": 2})
        return AgentResult(text="Вердикт", steps=2)

    events = collect(run)

    assert [kind for kind, _ in events] == ["status", "status", "status", "text", "done"]
    assert events[0][1] == {"step": 1}
    assert events[3][1] == {"text": "Вердикт"}
    assert events[4][1] == {"steps": 2, "limit_reached": False}


def test_figures_of_the_answer_go_with_the_text():
    figure = {"id": "doc~p1", "caption": "Рис. 1", "document": "ЯМЗ-236М2", "page": 1}

    async def run(emit):
        return AgentResult(text="Рисунок ниже", steps=1, figures=[figure])

    events = collect(run)

    assert events[0] == ("text", {"text": "Рисунок ниже", "figures": [figure]})


def test_interruption_gives_error_event_and_no_text():
    async def run(emit):
        await emit("status", {"step": 1})
        raise ConnectionError("обрыв")

    events = collect(run)

    assert [kind for kind, _ in events] == ["status", "error"]
    assert events[1][1] == {"message": "Ответ прерван, повторите."}


def test_llm_outage_carries_its_own_message():
    async def run(emit):
        raise LlmUnavailable("Ассистент недоступен, повторите.", LlmError("503"))

    events = collect(run)

    assert events == [("error", {"message": "Ассистент недоступен, повторите."})]


@pytest.fixture
def api(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'sse.db'}", Decimal("1"))
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(router)
    app.include_router(holder)
    state = app.state
    state.session_factory = factory
    state.adapters = make_adapters()
    state.scenario_engine = ENGINE
    state.texts = TEXTS
    state.journal_secrets = []
    state.limits = LIMITS
    state.agent_config = AgentConfig(max_steps=6, language="ru")
    state.ticket_template = TICKET_TEMPLATE
    state.manual_search = FakeSearch()
    state.llm = ScriptedLlm(*button_script())
    state.ledger = make_ledger(factory)
    with factory() as db:
        session = create_session(db, CAR)
        add_stand_photo(db, session, tmp_path / "uploads")
        session_id = session.public_id
    yield TestClient(app), state, factory, session_id
    engine.dispose()


def events(response) -> list[tuple[str, dict]]:
    return [parse_event(chunk) for chunk in response.text.strip().split("\n\n")]


def test_button_streams_statuses_then_text(api):
    client, _, factory, session_id = api

    response = client.post(f"/api/sessions/{session_id}/agent/stream", json={"kind": "button"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    got = events(response)
    kinds = [kind for kind, _ in got]
    assert kinds == ["status"] * 5 + ["text", "done"]
    assert got[1][1] == {"tool": "run_diagnostics"}
    assert "scenario" not in got[5][1]["verdict"]["code"]
    with factory() as db:
        assert db.scalar(select(Check)) is not None


def test_button_fills_the_session_journal(api):
    client, _, factory, session_id = api

    client.post(f"/api/sessions/{session_id}/agent/stream", json={"kind": "button"})

    with factory() as db:
        entries = [step.content for step in get_journal(db, parse_session_id(session_id))]
    kinds = [entry["kind"] for entry in entries]
    assert kinds.count("service") == 1
    assert kinds.count("step") >= 3
    outcomes = [entry["outcome"] for entry in entries if entry["kind"] == "step"]
    # Цикл закрывается ответом; дозапрос черновика после него идёт отдельным шагом «repair»
    assert outcomes.count("answer") == 1
    assert entries[-1]["outcome"] == "repair" and entries[-1]["price"]["step"] > 0


def test_chat_question_goes_through_the_same_stream(api):
    client, state, _, session_id = api
    state.llm = ScriptedLlm(say("Ответ"))
    body = {"kind": "chat", "text": "Что проверить?", "history": [{"role": "user", "content": "а"}]}

    response = client.post(f"/api/sessions/{session_id}/agent/stream", json=body)

    assert [kind for kind, _ in events(response)] == ["status", "text", "done"]
    messages = state.llm.requests[0][0]
    assert messages[-1] == {"role": "user", "content": "Что проверить?"}
    assert {"role": "user", "content": "а"} in messages


def test_llm_failure_mid_stream_keeps_session_intact(api):
    client, state, factory, session_id = api

    class Broken:
        async def complete(self, messages, tools):
            raise RuntimeError("упало")

    state.llm = Broken()

    response = client.post(f"/api/sessions/{session_id}/agent/stream", json={"kind": "button"})

    assert [kind for kind, _ in events(response)] == ["status", "error"]
    with factory() as db:
        assert db.scalar(select(DiagnosticSession)).status == SessionStatus.ACTIVE


def test_unknown_closed_session_and_empty_question_are_rejected(api):
    client, _, factory, session_id = api
    url = "/api/sessions/{}/agent/stream"

    assert client.post(url.format("DS-999999"), json={"kind": "button"}).status_code == 404
    assert client.post(url.format("abc"), json={"kind": "button"}).status_code == 404
    assert (
        client.post(url.format(session_id), json={"kind": "chat", "text": " "}).status_code == 422
    )
    with factory() as db:
        complete_session(db, db.scalar(select(DiagnosticSession)))
    assert client.post(url.format(session_id), json={"kind": "button"}).status_code == 409


def test_history_accepts_only_user_and_assistant_text(api):
    client, _, _, session_id = api
    body = {"kind": "chat", "text": "q", "history": [{"role": "tool", "content": "x"}]}

    assert client.post(f"/api/sessions/{session_id}/agent/stream", json=body).status_code == 422


def test_chat_without_vehicle_says_choose_vehicle_and_calls_nothing(api):
    client, state, factory, session_id = api
    state.llm = ScriptedLlm(say("x"))
    state.manual_search = FakeSearch()
    state.adapters = make_adapters()
    state.adapters.registry.card = lambda vehicle_id: None

    response = client.post(
        f"/api/sessions/{session_id}/agent/stream", json={"kind": "chat", "text": "Что проверить?"}
    )

    assert response.status_code == 200
    assert events(response) == [
        ("text", {"text": TEXTS["agent.choose_vehicle"]}),
        ("done", {"steps": 0, "limit_reached": False}),
    ]
    assert TEXTS["agent.choose_vehicle"] == "Выберите ТС."
    assert state.llm.requests == [] and state.manual_search.queries == []
    assert state.adapters.ml.calls == 0


def test_button_without_stand_photo_is_409_but_chat_works(api):
    client, state, factory, _ = api
    with factory() as db:
        bare = create_session(db, CAR).public_id
    url = f"/api/sessions/{bare}/agent/stream"

    response = client.post(url, json={"kind": "button"})
    assert response.status_code == 409 and response.json()["detail"] == "нет фото стенда"

    state.llm = ScriptedLlm(say("Ответ"))
    assert client.post(url, json={"kind": "chat", "text": "Что проверить?"}).status_code == 200
