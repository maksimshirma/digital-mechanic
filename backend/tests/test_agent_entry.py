import asyncio
from decimal import Decimal

import pytest

from app.agent.entry import AgentEntry
from app.agent.loop import AgentLoop
from app.agent.tools import build_registry
from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from tests.agent_fixtures import ScriptedLlm, make_context, say

BUTTON = "Получить результат диагностики."


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'entry.db'}", Decimal("1"))
    yield factory
    engine.dispose()


class SpyLoop(AgentLoop):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.runs: list[list[dict]] = []

    async def run(self, messages, emit=None):
        self.runs.append(messages)
        return await super().run(messages) if emit is None else await super().run(messages, emit)


def entry(factory, **kwargs):
    llm = ScriptedLlm(say("Ответ"))
    loop = SpyLoop(llm, build_registry(make_context(factory)), 6, "лимит")
    return AgentEntry(loop, BUTTON, **kwargs), loop, llm


def test_button_and_chat_use_the_same_loop_function(factory):
    agent, loop, _ = entry(factory)

    asyncio.run(agent.get_result([]))
    asyncio.run(agent.ask("Что с форсунками?", []))

    assert len(loop.runs) == 2
    assert loop.runs[0][-1] == {"role": "user", "content": BUTTON}
    assert loop.runs[1][-1] == {"role": "user", "content": "Что с форсунками?"}


def test_only_the_input_message_differs(factory):
    agent, loop, _ = entry(factory)
    history = [{"role": "user", "content": "раньше"}, {"role": "assistant", "content": "ок"}]

    asyncio.run(agent.get_result(history))
    asyncio.run(agent.ask("вопрос", history))

    assert loop.runs[0][:-1] == loop.runs[1][:-1] == history


def test_button_text_exists_in_locale():
    texts, _ = load_texts()

    assert texts["agent.button_message"] == BUTTON


def test_context_builder_is_used_for_both_inputs(factory):
    seen = []

    def build(history, message):
        seen.append(message["content"])
        return [{"role": "system", "content": "s"}, message]

    agent, loop, _ = entry(factory, build_messages=build)

    asyncio.run(agent.get_result([]))
    asyncio.run(agent.ask("q", []))

    assert seen == [BUTTON, "q"]
    assert all(run[0]["role"] == "system" for run in loop.runs)


def test_photos_go_in_the_same_user_message(factory):
    agent, loop, _ = entry(factory)

    asyncio.run(agent.ask("Что это?", [], images=["data:image/jpeg;base64,AAAA"]))

    content = loop.runs[0][-1]["content"]
    assert content[0] == {"type": "text", "text": "Что это?"}
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg")
