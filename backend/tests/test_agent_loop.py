import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.agent.loop import AgentLoop
from app.agent.tools import build_registry
from app.config.agent import AgentConfig
from app.db.bootstrap import prepare_database
from app.db.models import Check, DiagnosticSession, SessionStatus
from app.llm.client import LlmUnavailable
from tests.agent_fixtures import FakeSearch, ScriptedLlm, calls, make_context, say, tool_call

LIMIT_TEXT = "Не удалось завершить ответ."


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'loop.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def build(factory, llm, max_steps=6, **context):
    registry = build_registry(make_context(factory, **context))
    return AgentLoop(llm, registry, max_steps, LIMIT_TEXT)


def run(loop, text="Привет", emit=None):
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": text}]
    return asyncio.run(loop.run(messages, emit) if emit else loop.run(messages))


def test_agent_config_in_repo_has_six_steps():
    from app.config.loader import CONFIG_DIR
    from app.config.yaml_files import load_yaml_files

    files, errors = load_yaml_files(CONFIG_DIR, {"agent.yaml": AgentConfig})

    assert not errors
    assert files["agent.yaml"].max_steps == 6


def test_text_reply_ends_the_loop_at_once(factory):
    llm = ScriptedLlm(say("Всё в норме"))

    result = run(build(factory, llm))

    assert result.text == "Всё в норме"
    assert result.steps == 1
    assert len(llm.requests) == 1
    assert llm.requests[0][1]  # инструменты выданы


def test_tool_observation_goes_back_to_the_model(factory):
    llm = ScriptedLlm(
        calls(tool_call("c1", "run_diagnostics")),
        say("Вердикт готов"),
    )
    loop = build(factory, llm)

    result = run(loop)

    assert result.text == "Вердикт готов"
    assert result.steps == 2
    second_request = llm.requests[1][0]
    assert second_request[-2]["tool_calls"][0]["id"] == "c1"
    tool_message = second_request[-1]
    assert tool_message["role"] == "tool" and tool_message["tool_call_id"] == "c1"
    assert '"constraints"' in tool_message["content"]
    with factory() as db:
        assert db.scalar(select(Check)) is not None


def test_new_messages_hold_model_replies_and_observations(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))

    result = run(build(factory, llm))

    assert [m["role"] for m in result.new_messages] == ["assistant", "tool", "assistant"]
    assert len(result.usages) == 2


def test_sixth_request_goes_without_tools_and_explains_what_is_missing(factory):
    llm = ScriptedLlm(
        *[calls(tool_call(f"c{i}", "search_manual", query=f"q{i}")) for i in range(5)],
        say("Собрано мало: не хватило страницы руководства"),
    )
    loop = build(factory, llm, search=FakeSearch())

    result = run(loop)

    assert result.steps == 6 and result.limit_reached
    assert len(llm.requests) == 6
    assert all(tools for _, tools in llm.requests[:5])
    last_messages, last_tools = llm.requests[5]
    assert last_tools is None
    assert "Лимит шагов исчерпан" in last_messages[-1]["content"]
    assert result.text == "Собрано мало: не хватило страницы руководства"


def test_sixth_step_ignores_tool_calls_and_empty_text_gets_honest_fallback(factory):
    llm = ScriptedLlm(
        *[calls(tool_call(f"c{i}", "search_manual", query=f"q{i}")) for i in range(5)],
        calls(tool_call("c9", "search_manual", query="ещё")),
    )

    result = run(build(factory, llm, search=FakeSearch()))

    assert result.limit_reached
    assert result.text == LIMIT_TEXT
    assert result.steps == 6


def test_step_limit_comes_from_argument(factory):
    llm = ScriptedLlm(calls(tool_call("c", "search_manual", query="a")), say("Итог"))

    result = run(build(factory, llm, max_steps=2, search=FakeSearch()))

    assert result.steps == 2 and result.limit_reached
    assert llm.requests[1][1] is None


def test_status_events_are_emitted_per_step_and_tool(factory):
    events = []

    async def emit(kind, data):
        events.append((kind, data))

    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("Готово"))

    run(build(factory, llm), emit=emit)

    assert events == [
        ("status", {"step": 1}),
        ("status", {"tool": "run_diagnostics"}),
        ("status", {"step": 2}),
    ]


def test_llm_outage_leaves_session_intact(factory):
    class Down:
        async def complete(self, messages, tools):
            from app.llm.types import LlmError

            raise LlmUnavailable("Ассистент недоступен, повторите.", LlmError("503"))

    loop = build(factory, Down())

    with pytest.raises(LlmUnavailable):
        run(loop)

    with factory() as db:
        session = db.scalar(select(DiagnosticSession))
        assert session.status == SessionStatus.ACTIVE
