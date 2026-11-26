import asyncio
import json
from decimal import Decimal

import pytest

from app.agent.guard import RepeatGuard
from app.agent.loop import AgentLoop
from app.agent.tools import build_registry
from app.db.bootstrap import prepare_database
from tests.agent_fixtures import FakeSearch, ScriptedLlm, calls, make_context, say, tool_call


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'guard.db'}", Decimal("1"))
    yield factory
    engine.dispose()


@pytest.fixture
def setup(factory):
    search = FakeSearch()
    return RepeatGuard(build_registry(make_context(factory, search=search))), search


def run(guard, name, args):
    return asyncio.run(guard.execute(name, json.dumps(args, ensure_ascii=False)))


def test_first_call_runs_without_warning(setup):
    guard, search = setup

    observation = run(guard, "search_manual", {"query": "F08"})

    assert "warning" not in observation.text
    assert len(search.queries) == 1


def test_second_same_call_runs_with_warning_in_observation(setup):
    guard, search = setup
    run(guard, "search_manual", {"query": "F08"})

    observation = run(guard, "search_manual", {"query": "F08"})

    data = json.loads(observation.text)
    assert "уже был" in data["warning"]
    assert data["result"]["passages"]
    assert len(search.queries) == 2


def test_third_same_call_is_not_executed(setup):
    guard, search = setup
    for _ in range(2):
        run(guard, "search_manual", {"query": "F08"})

    observation = run(guard, "search_manual", {"query": "F08"})

    assert observation.is_error
    assert json.loads(observation.text)["error"] == "тот же вызов уже выполнен дважды"
    assert len(search.queries) == 2


def test_other_arguments_make_a_new_call(setup):
    guard, search = setup
    for _ in range(2):
        run(guard, "search_manual", {"query": "F08"})

    observation = run(guard, "search_manual", {"query": "F02"})

    assert "warning" not in observation.text and not observation.is_error
    assert len(search.queries) == 3


def test_argument_order_does_not_matter(setup):
    guard, _ = setup
    run(guard, "prepare_ticket_draft", {"conclusion": "x", "operations": ["y"]})

    observation = run(guard, "prepare_ticket_draft", {"operations": ["y"], "conclusion": "x"})

    assert "warning" in json.loads(observation.text)


def test_loop_counts_repeats_per_message_only(factory):
    search = FakeSearch()
    repeat = tool_call("c", "search_manual", query="F08")
    llm = ScriptedLlm(calls(repeat), calls(repeat), calls(repeat), say("Итог"))
    loop = AgentLoop(llm, build_registry(make_context(factory, search=search)), 6, "лимит")

    result = asyncio.run(loop.run([{"role": "user", "content": "q"}]))

    assert result.text == "Итог"
    assert len(search.queries) == 2
    tool_texts = [m["content"] for m in result.new_messages if m["role"] == "tool"]
    assert "warning" in tool_texts[1] and "уже выполнен дважды" in tool_texts[2]

    # Новое сообщение механика — новый счёт
    llm = ScriptedLlm(calls(repeat), say("Снова"))
    loop = AgentLoop(llm, build_registry(make_context(factory, search=search)), 6, "лимит")
    asyncio.run(loop.run([{"role": "user", "content": "ещё"}]))
    assert len(search.queries) == 3
