from decimal import Decimal

import pytest
from sqlalchemy import select

from app.adapters.result import Attempt, Ok
from app.config.texts import load_texts
from app.db.models import DiagnosticSession, SessionStatus, SpendKind, SpendRecord
from app.llm.types import LlmReply, Usage
from tests.agent_fixtures import ScriptedLlm, button_script, make_adapters, ml_body, say
from tests.spend_fixtures import make_ledger
from tests.test_agent_photos import JPEG
from tests.test_agent_stream import (
    api,  # noqa: F401
    events,
)

TEXTS, _ = load_texts()
S44_TEXT = "Лимит подписки исчерпан, обратитесь к администратору."


def exhaust(factory, amount="1"):
    ledger = make_ledger(factory)
    ledger.record(SpendKind.LLM, Decimal(amount))


class Counting:
    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, messages, tools):
        self.calls += 1
        return LlmReply(message=say("x"), usage=Usage(), model="fake")


def call(client, session_id, **body):
    return client.post(f"/api/sessions/{session_id}/agent/stream", json={"kind": "button", **body})


@pytest.mark.parametrize("body", [{"kind": "button"}, {"kind": "chat", "text": "Что проверить?"}])
def test_exhausted_limit_gives_s44_without_ml_and_llm(api, body):  # noqa: F811
    client, state, factory, session_id = api
    state.llm = Counting()
    state.adapters = make_adapters()
    exhaust(factory)

    response = client.post(f"/api/sessions/{session_id}/agent/stream", json=body)

    assert response.status_code == 200
    assert events(response) == [
        ("text", {"text": S44_TEXT, "subscription_limit": True}),
        ("done", {"steps": 0, "limit_reached": False}),
    ]
    assert state.llm.calls == 0 and state.adapters.ml.calls == 0


def test_session_stays_active_after_s44(api):  # noqa: F811
    client, _, factory, session_id = api
    exhaust(factory)

    call(client, session_id)

    with factory() as db:
        assert db.scalar(select(DiagnosticSession)).status == SessionStatus.ACTIVE


def test_limit_is_reached_exactly_at_the_limit(api):  # noqa: F811
    client, state, factory, session_id = api
    exhaust(factory, "0.99")
    state.llm = ScriptedLlm(say("Ответ"))

    assert events(call(client, session_id, kind="chat", text="q"))[0][0] == "status"
    exhaust(factory, "0.01")

    assert events(call(client, session_id, kind="chat", text="q"))[0][0] == "text"


def test_started_request_finishes_even_if_it_crosses_the_limit(api):  # noqa: F811
    client, state, factory, session_id = api
    exhaust(factory, "0.99")
    state.adapters = make_adapters(
        Ok(ml_body(), (Attempt(__import__("datetime").datetime.now(), "200"),))
    )
    state.llm = ScriptedLlm(*button_script())

    first = events(call(client, session_id))

    assert first[-1][0] == "done" and not first[-2][1].get("subscription_limit")
    with factory() as db:
        assert sum(r.cost_usd for r in db.scalars(select(SpendRecord))) > Decimal("1")
    assert events(call(client, session_id))[0] == (
        "text",
        {"text": S44_TEXT, "subscription_limit": True},
    )


def test_plate_at_limit_offers_list_without_llm(api):  # noqa: F811
    client, state, factory, _ = api
    state.llm = Counting()
    exhaust(factory)

    response = client.post("/api/plate/recognize", json={"image": JPEG})

    assert response.status_code == 200
    data = response.json()
    assert (data["status"], data["reason"]) == ("choose_from_list", "limit_exceeded")
    assert [v["vehicle_id"] for v in data["vehicles"]] == ["P456AT178"]
    assert state.llm.calls == 0


def test_other_paths_work_at_limit(api, strict_access):  # noqa: F811
    _, _, factory, _ = api
    exhaust(factory)
    state = strict_access.app.state
    state.ledger = make_ledger(factory)
    state.library = type("L", (), {"documents": lambda self: []})()
    strict_access.post("/api/auth/login", json={"code": "demo-chief"})

    assert strict_access.get("/api/subscription/usage").status_code == 200
    assert strict_access.get("/api/library/documents").status_code == 200
    del state.ledger, state.library
