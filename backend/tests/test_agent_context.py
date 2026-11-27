import re
from datetime import date
from decimal import Decimal

import pytest

from app.agent.context import SessionFacts, build_context, facts_text, load_facts, reference_text
from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.sessions import create_session
from app.db.tickets import save_draft
from app.rules.result import ScenarioResult
from tests.agent_fixtures import CAR, ml_body
from tests.rules_fixtures import DIESEL_236, DIESEL_536, stored

TEXTS, _ = load_texts()
TODAY = date(2026, 11, 26)
HISTORY = [{"role": "user", "content": "раньше"}, {"role": "assistant", "content": "ответ"}]
USER = {"role": "user", "content": "Что дальше?"}


def build(facts, history=HISTORY, today=TODAY, prompt="Ты помощник механика"):
    return build_context(prompt, TEXTS, facts, today, history, USER)


def test_order_is_system_then_facts_then_history_then_new_message():
    messages = build(SessionFacts(DIESEL_236))

    assert [m["role"] for m in messages] == ["system", "user", "user", "assistant", "user"]
    assert messages[0]["content"].startswith("Ты помощник механика")
    assert messages[1]["content"].startswith("[Факты сессии]")
    assert messages[2:4] == HISTORY
    assert messages[-1] == USER


def test_reference_has_all_fault_codes_and_no_scenario_dictionary():
    text = reference_text(TEXTS)

    assert "сценари" not in text.lower() and not re.search(r"S\d\d", text)
    for number in range(1, 15):
        assert f"F{number:02d}: " in text
    assert "F08: Дизельная топливоподача" in text


def test_stable_prefix_does_not_depend_on_session_date_or_question():
    first = build(SessionFacts(DIESEL_236), today=TODAY)
    other = build_context(
        "Ты помощник механика",
        TEXTS,
        SessionFacts(DIESEL_536, check=ml_body()),
        date(2027, 1, 1),
        [],
        {"role": "user", "content": "другое"},
    )

    assert first[0] == other[0]


def test_facts_hold_card_date_check_scenario_and_draft():
    facts = SessionFacts(
        DIESEL_236,
        check=ml_body(),
        scenario=stored("S11"),
        draft={"conclusion": "Жёсткая работа"},
    )

    text = facts_text(facts, TODAY, TEXTS)

    assert "2026-11-26" in text
    assert "ЯМЗ-236М2" in text and "дизель" in text
    assert '"anomaly_type": "F08"' in text
    assert '"constraints"' in text and "менять их нельзя" in text
    assert '"ticket"' in text and "S11" not in text and "сценари" not in text.lower()
    assert "Отклонение. Дать проверки" in text  # текст действия, не ключ
    assert "Жёсткая работа" in text


def test_facts_without_check_say_so_and_omit_scenario_and_draft():
    text = facts_text(SessionFacts(DIESEL_236), TODAY, TEXTS)

    assert "Валидной проверки в сессии нет" in text
    assert "Сценарий" not in text and "Черновик" not in text


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'ctx.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


def test_load_facts_reads_last_valid_check_scenario_and_draft(db):
    session = create_session(db, CAR)
    add_check(db, session, ml_body("S-0001", status="normal", anomaly_type=None), stored("S00"))
    add_check(db, session, ml_body("S-0002", status="check_failed", anomaly_type=None), None)
    add_check(db, session, ml_body("S-0003"), stored("S11"))
    save_draft(db, session, {"conclusion": "x"})

    facts = load_facts(db, session.id, DIESEL_236)

    assert facts.check["session_id"] == "S-0003"
    assert isinstance(facts.scenario, ScenarioResult) and facts.scenario.scenario == "S11"
    assert facts.draft == {"conclusion": "x"}


def test_load_facts_of_empty_session(db):
    session = create_session(db, CAR)

    facts = load_facts(db, session.id, DIESEL_236)

    assert (facts.check, facts.scenario, facts.draft) == (None, None, None)


def search_exchange(call_id: str, query: str) -> list[dict]:
    from tests.agent_fixtures import calls, tool_call

    return [
        calls(tool_call(call_id, "search_manual", query=query)),
        {"role": "tool", "tool_call_id": call_id, "content": '{"passages": []}'},
    ]


def contents(messages):
    return [m.get("content") for m in messages]


def test_history_keeps_only_last_ten_messages():
    from app.agent.context import prune_history

    history = [{"role": "user", "content": f"м{i}"} for i in range(15)]

    assert contents(prune_history(history)) == [f"м{i}" for i in range(5, 15)]


def test_old_search_observations_are_dropped_with_their_calls():
    from app.agent.context import prune_history

    history = [
        {"role": "user", "content": "вопрос"},
        *search_exchange("s1", "F08"),
        {"role": "assistant", "content": "ответ по руководству"},
    ]

    kept = prune_history(history)

    assert contents(kept) == ["вопрос", "ответ по руководству"]
    assert not any(m["role"] == "tool" or m.get("tool_calls") for m in kept)


def test_other_tool_exchanges_stay_and_mixed_calls_keep_only_non_search():
    from app.agent.context import prune_history
    from tests.agent_fixtures import calls, tool_call

    history = [
        calls(tool_call("d1", "run_diagnostics"), tool_call("s1", "search_manual", query="x")),
        {"role": "tool", "tool_call_id": "d1", "content": "{}"},
        {"role": "tool", "tool_call_id": "s1", "content": "{}"},
    ]

    kept = prune_history(history)

    assert [c["id"] for c in kept[0]["tool_calls"]] == ["d1"]
    assert [m["tool_call_id"] for m in kept[1:]] == ["d1"]


def test_cut_does_not_leave_orphan_tool_message():
    from app.agent.context import prune_history
    from tests.agent_fixtures import calls, tool_call

    history = [
        calls(tool_call("d1", "run_diagnostics")),
        {"role": "tool", "tool_call_id": "d1", "content": "{}"},
        *[{"role": "user", "content": f"м{i}"} for i in range(9)],
    ]

    kept = prune_history(history)

    assert kept[0]["role"] == "user" and len(kept) == 9


def test_build_context_applies_history_rules():
    history = [{"role": "user", "content": "старый"}, *search_exchange("s1", "F08")]

    messages = build(SessionFacts(DIESEL_236), history=history)

    assert contents(messages[2:]) == ["старый", "Что дальше?"]


def test_observations_of_current_cycle_stay_in_the_loop(tmp_path):
    import asyncio

    from app.agent.loop import AgentLoop
    from app.agent.tools import build_registry
    from tests.agent_fixtures import FakeSearch, ScriptedLlm, calls, make_context, say, tool_call

    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'loop.db'}", Decimal("1"))
    llm = ScriptedLlm(calls(tool_call("c1", "search_manual", query="F08")), say("Итог"))
    loop = AgentLoop(llm, build_registry(make_context(factory, search=FakeSearch())), 6, "лимит")

    asyncio.run(loop.run(build(SessionFacts(DIESEL_236), history=[])))

    second = llm.requests[1][0]
    assert any(m["role"] == "tool" and "passages" in m["content"] for m in second)
    engine.dispose()


def test_facts_list_the_manuals_of_the_engine_for_the_document_argument():
    from datetime import date

    from app.agent.context import SessionFacts, facts_text
    from tests.rules_fixtures import DIESEL_236

    text = facts_text(
        SessionFacts(card=DIESEL_236, documents=("ЯМЗ-236М2 РЭ", "ЯМЗ-236М2 РК")),
        date(2026, 1, 1),
        {},
    )

    assert "аргумент document поиска): ЯМЗ-236М2 РЭ; ЯМЗ-236М2 РК" in text
    assert "аргумент document" not in facts_text(
        SessionFacts(card=DIESEL_236), date(2026, 1, 1), {}
    )
