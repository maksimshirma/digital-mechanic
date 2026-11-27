import asyncio
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.agent.assembly import build_agent
from app.config.agent import AgentConfig
from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from app.db.models import Draft
from app.llm.client import LlmUnavailable
from tests.agent_fixtures import (
    NORMAL_JSON,
    VERDICT_JSON,
    FakeSearch,
    ScriptedLlm,
    button_script,
    calls,
    make_context,
    ok,
    say,
    tool_call,
)

TEXTS, _ = load_texts()
CONFIG = AgentConfig(max_steps=6, language="ru")
DRAFT_CALL = calls(
    tool_call(
        "d1",
        "prepare_ticket_draft",
        conclusion="Жёсткая работа форсунок",
        operations=["Проверить форсунки"],
        references=[{"manual": "ЯМЗ-236М2", "pdf_page": 12}],
    )
)


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'req.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def run_button(factory, llm, **context):
    entry = build_agent(
        llm=llm,
        tool_context=make_context(factory, search=FakeSearch(), **context),
        texts=TEXTS,
        config=CONFIG,
        today=lambda: date(2026, 11, 26),
    )
    return asyncio.run(entry.get_result([]))


def drafts(factory) -> int:
    with factory() as db:
        return db.scalar(select(func.count()).select_from(Draft))


class UnavailableOnDraftRequest(ScriptedLlm):
    async def complete(self, messages, tools):
        if tools and [t["function"]["name"] for t in tools] == ["prepare_ticket_draft"]:
            self.requests.append((list(messages), tools))
            raise LlmUnavailable("недоступна", None)
        return await super().complete(messages, tools)


def test_missing_draft_is_requested_once_with_only_the_draft_tool(factory):
    llm = ScriptedLlm(*button_script(), DRAFT_CALL)

    result = run_button(factory, llm)

    assert drafts(factory) == 1
    assert result.verdict["ticket"]["draft_ready"] is True
    messages, tools = llm.requests[-1]
    assert [t["function"]["name"] for t in tools] == ["prepare_ticket_draft"]
    assert messages[-1] == {"role": "user", "content": TEXTS["agent.draft_request"]}
    assert len(llm.requests) == 4


def test_request_is_outside_the_step_limit(factory):
    llm = ScriptedLlm(*button_script(), DRAFT_CALL)

    result = run_button(factory, llm)

    assert result.steps == 3 and result.limit_reached is False
    assert len(result.usages) == 4


def test_draft_prepared_in_the_loop_needs_no_request(factory):
    script = [
        button_script()[0],
        button_script()[1],
        DRAFT_CALL,
        say(VERDICT_JSON),
    ]
    llm = ScriptedLlm(*script)

    result = run_button(factory, llm)

    assert drafts(factory) == 1
    assert result.verdict["ticket"]["draft_ready"] is True
    assert len(llm.requests) == 4  # цикл из четырёх шагов, дозапроса нет


def test_second_miss_marks_draft_not_ready_without_more_requests(factory):
    llm = ScriptedLlm(*button_script(), say("не буду"))

    result = run_button(factory, llm)

    assert drafts(factory) == 0
    assert result.verdict["ticket"]["draft_ready"] is False
    assert result.verdict["ticket"]["offer"] is True
    assert len(llm.requests) == 4


def test_unavailable_model_on_request_marks_draft_not_ready(factory):
    llm = UnavailableOnDraftRequest(*button_script())

    result = run_button(factory, llm)

    assert result.verdict["ticket"]["draft_ready"] is False
    assert len(llm.requests) == 4


def test_scenario_without_ticket_does_not_request_a_draft(factory):
    normal = ok(
        status="normal", anomaly_type=None, anomaly_title=None, anomaly_score=0.05, confidence=0.81
    )
    llm = ScriptedLlm(*button_script(NORMAL_JSON))

    result = run_button(factory, llm, ml_outcome=normal)

    assert drafts(factory) == 0
    assert result.verdict["ticket"] == {
        "offer": False,
        "warning": None,
        "checks": [],
        "draft_ready": False,
    }
    assert len(llm.requests) == 3


def test_offer_block_has_phrase_from_dictionary_and_no_warning_for_plain_offer(factory):
    llm = ScriptedLlm(*button_script(), DRAFT_CALL)

    ticket = run_button(factory, llm).verdict["ticket"]

    assert ticket == {
        "offer": True,
        "message": TEXTS["ticket.offer"],
        "warning": None,
        "checks": [],
        "draft_ready": True,
    }


def test_s13_offer_carries_warning_text_and_checks_from_verdict(factory):
    s13 = ok(confidence=0.6, anomaly_score=0.6)
    llm = ScriptedLlm(*button_script(), DRAFT_CALL)

    verdict = run_button(factory, llm, ml_outcome=s13).verdict

    assert "scenario" not in verdict["code"]
    assert verdict["ticket"]["warning"] == TEXTS["scenario.S13.ticket_warning"]
    assert verdict["ticket"]["checks"] == verdict["agent"]["repair"] == ["Проверить форсунки"]
    assert verdict["ticket"]["offer"] is True


def test_service_failure_verdict_offers_no_ticket(factory):
    from tests.agent_fixtures import failure

    llm = ScriptedLlm(*button_script())

    ticket = run_button(factory, llm, ml_outcome=failure()).verdict["ticket"]

    assert ticket["offer"] is False and ticket["draft_ready"] is False


def stored_draft(factory) -> dict:
    with factory() as db:
        return db.scalar(select(Draft)).fields


@pytest.mark.parametrize(
    ("changes", "scenario"),
    [
        ({"confidence": 0.3, "anomaly_score": 0.9}, "S14"),
        ({"anomaly_type": "F12", "anomaly_title": "Зажигание"}, "S19"),
    ],
)
def test_insufficient_verdict_gets_a_draft_made_by_the_code(factory, changes, scenario):
    llm = ScriptedLlm(*button_script('{"limitations": ["Причину определить нельзя"]}'))

    result = run_button(factory, llm, ml_outcome=ok(**changes))

    assert result.verdict["code"]["kind"] == "insufficient"
    assert result.verdict["ticket"]["offer"] is True and result.verdict["ticket"]["draft_ready"]
    assert len(llm.requests) == 3  # дозапроса черновика у модели нет
    draft = stored_draft(factory)
    assert draft["operations"] == [TEXTS["ticket.defect_operation"]]
    assert draft["references"] == [] and draft["spare_parts"] == []
    assert draft["urgency"] == "medium"
    assert draft["conclusion"].startswith(TEXTS["ticket.insufficient_conclusion"])
    assert "S1" not in draft["conclusion"] and scenario not in draft["conclusion"]


def test_draft_conclusion_names_the_fault_when_ml_gave_a_title(factory):
    llm = ScriptedLlm(*button_script('{"limitations": []}'))

    run_button(factory, llm, ml_outcome=ok(confidence=0.3, anomaly_title="Форсунки"))

    assert stored_draft(factory)["conclusion"].endswith(
        "Неисправность по данным проверки: Форсунки."
    )


def test_failed_check_offers_no_ticket_and_no_draft(factory):
    llm = ScriptedLlm(*button_script("{}"))

    result = run_button(factory, llm, ml_outcome=ok(status="check_failed"))

    assert result.verdict["code"]["kind"] == "failed"
    assert result.verdict["ticket"]["offer"] is False and drafts(factory) == 0
