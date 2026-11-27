import asyncio
from datetime import date
from decimal import Decimal

import pytest

from app.agent.assembly import build_agent, system_prompt
from app.config.agent import AgentConfig
from app.config.texts import load_texts
from app.db.bootstrap import prepare_database
from tests.agent_fixtures import (
    FakeSearch,
    ScriptedLlm,
    button_script,
    calls,
    failure,
    make_context,
    say,
    tool_call,
)

TEXTS, _ = load_texts()
CONFIG = AgentConfig(max_steps=6, language="ru")


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'asm.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def test_prompt_comes_from_dictionary_with_language_from_config():
    text = system_prompt(TEXTS, CONFIG)

    assert "Отвечай на русском языке" in text
    assert "prepare_ticket_draft" in text and "документ, стр." in text


def test_agent_language_must_exist_in_dictionary():
    from app.config.agent_checks import check_agent

    assert check_agent({"agent.yaml": CONFIG}, TEXTS) == []
    errors = check_agent({"agent.yaml": AgentConfig(max_steps=6, language="xx")}, TEXTS)
    assert errors == [
        "config/agent.yaml: language — ключа «agent.language.xx» нет в backend/app/locales/ru.json"
    ]


def agent(factory, llm):
    return build_agent(
        llm=llm,
        tool_context=make_context(factory, search=FakeSearch()),
        texts=TEXTS,
        config=CONFIG,
        today=lambda: date(2026, 11, 26),
    )


def test_model_facing_texts_do_not_mention_scenarios():
    texts = [system_prompt(TEXTS, CONFIG), TEXTS["agent.draft_request"]]

    assert all("сценари" not in text.lower() for text in texts)
    assert "ограничения проверки" in texts[0].lower()


def test_verdict_of_failed_cycle_gets_flag_from_engine_decision_not_from_model(factory):
    llm = ScriptedLlm(calls(tool_call("c1", "run_diagnostics")), say("{}"))
    context = make_context(factory, ml_outcome=failure())
    entry = build_agent(
        llm=llm,
        tool_context=context,
        texts=TEXTS,
        config=CONFIG,
        today=lambda: date(2026, 11, 26),
    )

    result = asyncio.run(entry.get_result([]))

    code = result.verdict["code"]
    assert code["retry_record"] is True and code["subscription_limit"] is False
    assert "scenario" not in code
    tool_message = llm.requests[1][0][-1]
    assert "S42" not in tool_message["content"] and "scenario" not in tool_message["content"]


def test_button_and_chat_requests_use_the_context_builder_with_scenario(factory):
    llm = ScriptedLlm(*button_script(), say("Ответ на вопрос"))
    entry = agent(factory, llm)

    asyncio.run(entry.get_result([]))
    asyncio.run(entry.ask("Что проверить?", []))

    # Четвёртый запрос — дозапрос черновика после вердикта, чат идёт пятым
    button_request, chat_request = llm.requests[0][0], llm.requests[4][0]
    for request in (button_request, chat_request):
        assert request[0]["role"] == "system" and "цифровой механик" in request[0]["content"]
        assert "2026-11-26" in request[1]["content"]
    # В кнопке проверки ещё нет, после неё сценарий и ограничения идут в контекст чата
    assert "Валидной проверки в сессии нет" in button_request[1]["content"]
    assert '"constraints"' in chat_request[1]["content"]
    assert "S11" not in chat_request[1]["content"]
    assert "менять их нельзя" in chat_request[1]["content"]


def test_llm_factory_builds_client_from_settings():
    import httpx

    from app.config.loader import load_config
    from app.llm.factory import build_llm_client

    config = load_config()
    client, http = build_llm_client(config.settings, config.texts)

    assert isinstance(http, httpx.AsyncClient)
    assert client._model == config.settings.llm_model
    assert client._fallback_model == config.settings.llm_fallback_model
