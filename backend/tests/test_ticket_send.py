import asyncio
import json
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest
from fastapi import APIRouter, FastAPI
from sqlalchemy import func, select

from app.adapters.result import Failure, FailureScenario, Ok
from app.config.agent import AgentConfig
from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.models import (
    DiagnosticSession,
    Document,
    DocumentCitation,
    DocumentStatus,
    JournalStep,
    SessionStatus,
    Ticket,
)
from app.db.search import get_journal, parse_session_id
from app.db.sessions import create_session
from app.db.tickets import get_draft, save_draft
from app.tickets.api import router
from tests.agent_fixtures import CAR, LIMITS, TICKET_TEMPLATE, make_adapters
from tests.rules_fixtures import stored
from tests.spend_fixtures import make_ledger

TEXTS, _ = load_texts()
OFFER = replace(stored("S11"), ticket="offer", urgency="medium")
ENGINE = "ЯМЗ-236М2"
FIELDS = {
    "vehicle_id": CAR,
    "session_id": "S-0005",
    "anomaly_type": "F08",
    "conclusion": "Жёсткая работа форсунок",
    "urgency": "medium",
    "operations": ["Проверить форсунки"],
    "spare_parts": [],
    "references": [{"manual": ENGINE, "pdf_page": 12}],
}


class FakeToir:
    def __init__(self, *outcomes, delay: float = 0) -> None:
        self.outcomes = list(outcomes) or [Ok("TKT-0001")]
        self.bodies: list[dict] = []
        self.delay = delay

    async def create_ticket(self, body):
        self.bodies.append(body)
        await asyncio.sleep(self.delay)
        return self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]


def toir_failure(reason: str) -> Failure:
    return Failure(FailureScenario.TOIR_FAILED, reason, {"status_code": 503})


@pytest.fixture
def env(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'send.db'}", Decimal("1"))
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(router)
    app.include_router(holder)
    state = app.state
    state.session_factory = factory
    state.texts = TEXTS
    state.ticket_template = TICKET_TEMPLATE
    state.adapters = make_adapters()
    state.journal_secrets = []
    state.limits = LIMITS
    with factory() as db:
        session = create_session(db, CAR)
        add_check(
            db,
            session,
            {"vehicle_id": CAR, "session_id": "S-0005", "status": "anomaly", "anomaly_type": "F08"},
            OFFER,
        )
        db.add(
            JournalStep(
                session_id=session.id,
                position=1,
                content={
                    "kind": "step",
                    "calls": [
                        {
                            "name": "search_manual",
                            "arguments": {"query": "F08"},
                            "observation": json.dumps(
                                {
                                    "engine_model": ENGINE,
                                    "passages": [{"document": ENGINE, "page": 12, "text": "т"}],
                                }
                            ),
                        }
                    ],
                },
            )
        )
        db.add(
            Document(
                id="doc-0",
                title=ENGINE,
                file_path="manuals/a.pdf",
                engine_models=[ENGINE],
                file_hash="h",
                status=DocumentStatus.READY,
            )
        )
        db.commit()
        public_id = session.public_id
    yield app, factory, public_id
    engine.dispose()


def use_toir(app, toir):
    app.state.adapters = replace(make_adapters(), toir=toir)
    return toir


def draft_state(factory, public_id, *, confirmations: int, fields=None):
    from app.db.tickets import confirm_draft

    with factory() as db:
        session = db.get(DiagnosticSession, parse_session_id(public_id))
        save_draft(db, session, {**FIELDS, **(fields or {})})
        for _ in range(confirmations):
            confirm_draft(db, session)


def post(app, public_id):
    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await client.post(f"/api/sessions/{public_id}/ticket")

    return asyncio.run(go())


def journal_of(factory, public_id) -> list[dict]:
    with factory() as db:
        return [step.content for step in get_journal(db, parse_session_id(public_id))]


def count(factory, model) -> int:
    with factory() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_without_first_confirmation_nothing_is_sent(env):
    app, factory, sid = env
    toir = use_toir(app, FakeToir())
    draft_state(factory, sid, confirmations=0)

    response = post(app, sid)

    assert response.status_code == 422
    assert [r["code"] for r in response.json()["reasons"]] == ["not_confirmed"]
    assert toir.bodies == [] and count(factory, Ticket) == 0


def test_second_press_confirms_and_sends(env):
    app, factory, sid = env
    toir = use_toir(app, FakeToir(Ok("TKT-0042")))
    draft_state(factory, sid, confirmations=1)

    response = post(app, sid)

    assert response.status_code == 201
    assert response.json() == {
        "ticket_id": "TKT-0042",
        "message": TEXTS["ticket.created"].format(ticket_id="TKT-0042"),
    }
    (body,) = toir.bodies
    assert body == {**FIELDS, "spare_parts": []}
    with factory() as db:
        assert db.scalar(select(Ticket.ticket_id)) == "TKT-0042"
        session = db.get(DiagnosticSession, parse_session_id(sid))
        assert session.status == SessionStatus.COMPLETED


def test_message_number_is_the_toir_answer_not_made_up(env):
    app, factory, sid = env
    use_toir(app, FakeToir(Ok("TKT-7777")))
    draft_state(factory, sid, confirmations=1)

    assert "TKT-7777" in post(app, sid).json()["message"]


def test_hook_refusal_is_422_with_reasons_and_nothing_sent(env):
    app, factory, sid = env
    toir = use_toir(app, FakeToir())
    draft_state(
        factory, sid, confirmations=1, fields={"references": [{"manual": ENGINE, "pdf_page": 99}]}
    )

    response = post(app, sid)

    assert response.status_code == 422
    (reason,) = response.json()["reasons"]
    assert reason["code"] == "reference_not_found" and reason["message"]
    assert toir.bodies == [] and count(factory, Ticket) == 0
    alerts = [e for e in journal_of(factory, sid) if e["kind"] == "alert"]
    assert [(a["type"], a["text"]) for a in alerts] == [
        ("hook_denied", "Отказ перед отправкой заявки: reference_not_found")
    ]


@pytest.mark.parametrize(
    ("reason", "key"), [("unavailable", "toir_unavailable"), ("rejected", "toir_rejected")]
)
def test_toir_failure_is_502_s43_and_draft_is_kept(env, reason, key):
    app, factory, sid = env
    use_toir(app, FakeToir(toir_failure(reason)))
    draft_state(factory, sid, confirmations=1)

    response = post(app, sid)

    assert response.status_code == 502
    assert response.json() == {
        "scenario": "S43",
        "kind": reason,
        "message": TEXTS[f"ticket.{key}"],
    }
    with factory() as db:
        assert get_draft(db, db.get(DiagnosticSession, parse_session_id(sid))) is not None
    assert count(factory, Ticket) == 0


def test_retry_after_toir_comes_back_gives_201(env):
    app, factory, sid = env
    toir = use_toir(app, FakeToir(toir_failure("unavailable"), Ok("TKT-0001")))
    draft_state(factory, sid, confirmations=1)

    first, second = post(app, sid), post(app, sid)

    assert (first.status_code, second.status_code) == (502, 201)
    assert second.json()["ticket_id"] == "TKT-0001"
    assert len(toir.bodies) == 2 and count(factory, Ticket) == 1


def test_repeat_after_success_returns_the_same_ticket_without_new_call(env):
    app, factory, sid = env
    toir = use_toir(app, FakeToir(Ok("TKT-0001")))
    draft_state(factory, sid, confirmations=1)

    first, second = post(app, sid), post(app, sid)

    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json()["ticket_id"] == first.json()["ticket_id"] == "TKT-0001"
    assert len(toir.bodies) == 1 and count(factory, Ticket) == 1


def test_simultaneous_presses_create_one_ticket(env):
    app, factory, sid = env
    toir = use_toir(app, FakeToir(Ok("TKT-0001"), delay=0.05))
    draft_state(factory, sid, confirmations=1)

    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await asyncio.gather(
                *(client.post(f"/api/sessions/{sid}/ticket") for _ in range(3))
            )

    responses = asyncio.run(go())

    assert sorted(r.status_code for r in responses) == [200, 200, 201]
    assert {r.json()["ticket_id"] for r in responses} == {"TKT-0001"}
    assert len(toir.bodies) == 1 and count(factory, Ticket) == 1


def test_ticket_documents_are_cited_by_the_session(env):
    app, factory, sid = env
    use_toir(app, FakeToir())
    draft_state(factory, sid, confirmations=1)

    post(app, sid)

    with factory() as db:
        assert db.scalar(select(DocumentCitation.document_id)) == "doc-0"


def test_no_draft_is_404_and_unknown_session_404(env):
    app, _factory, sid = env
    use_toir(app, FakeToir())

    assert post(app, sid).status_code == 404
    assert post(app, "DS-999999").status_code == 404


def test_chat_yes_is_not_a_confirmation(env):
    """«Да» в чате идёт в агента: подтверждений не даёт, заявку не отправляет."""
    from fastapi.testclient import TestClient

    from app.agent.api import router as agent_router
    from tests.agent_fixtures import ENGINE as RULES_ENGINE
    from tests.agent_fixtures import FakeSearch, ScriptedLlm, say

    app, factory, sid = env
    holder = APIRouter(prefix="/api")
    holder.include_router(agent_router)
    app.include_router(holder)
    toir = use_toir(app, FakeToir())
    app.state.scenario_engine = RULES_ENGINE
    app.state.agent_config = AgentConfig(max_steps=6, language="ru")
    app.state.ledger = make_ledger(factory)
    app.state.manual_search = FakeSearch()
    app.state.llm = ScriptedLlm(say("Подтвердите кнопкой в приложении."))
    draft_state(factory, sid, confirmations=0)

    response = TestClient(app).post(
        f"/api/sessions/{sid}/agent/stream",
        json={"kind": "chat", "text": "да, отправляй", "history": []},
    )

    assert response.status_code == 200
    with factory() as db:
        draft = get_draft(db, db.get(DiagnosticSession, parse_session_id(sid)))
        assert draft.first_confirmed_at is None and draft.second_confirmed_at is None
    assert toir.bodies == [] and count(factory, Ticket) == 0
