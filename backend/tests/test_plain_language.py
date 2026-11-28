import asyncio
import json

import pytest

from app.agent.assembly import system_prompt
from app.agent.chat_hook import finalize_chat
from app.agent.loop import AgentResult
from app.agent.plain import clean_codes
from app.agent.verdict import InvalidVerdict, finalize_verdict, make_verdict
from app.config.agent import AgentConfig
from app.config.loader import CONFIG_DIR
from app.config.plain_language import PlainLanguageConfig
from app.config.registry import SCHEMAS
from app.config.texts import load_texts
from app.config.yaml_files import load_yaml_files
from tests.agent_fixtures import VERDICT_JSON, ScriptedLlm, say
from tests.test_agent_verdict import MESSAGES, diagnostics, facts_of, search
from tests.test_response_hook_chat import make_hook

TEXTS, _ = load_texts()
AGENT = AgentConfig(max_steps=6, language="ru")


def real_config() -> PlainLanguageConfig:
    files, errors = load_yaml_files(CONFIG_DIR, {"plain-language.yaml": PlainLanguageConfig})
    assert errors == []
    return files["plain-language.yaml"]


def test_config_file_is_registered_and_valid():
    assert SCHEMAS["plain-language.yaml"] is PlainLanguageConfig
    config = real_config()
    assert config.max_items == 5 and config.max_item_length == 150 and config.terms


def test_prompt_carries_the_rule_terms_and_limits():
    config = real_config()

    prompt = system_prompt(TEXTS, AGENT, config)

    assert "поясни его в скобках" in prompt
    assert "дефектовка — осмотр и проверка двигателя в мастерской" in prompt
    assert "не больше 5 пунктов" in prompt and "не больше 150 символов" in prompt


def test_editing_the_config_changes_the_prompt_without_code_changes():
    custom = PlainLanguageConfig(max_items=3, max_item_length=80, terms={"ГРМ": "клапаны"})

    prompt = system_prompt(TEXTS, AGENT, custom)

    assert "ГРМ — клапаны" in prompt and "не больше 3 пунктов" in prompt
    assert "дефектовка —" not in prompt


def test_prompt_without_config_has_no_rule():
    assert "поясни его в скобках" not in system_prompt(TEXTS, AGENT)


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("Сценарий S11: ремонт", "Сценарий: ремонт"),
        ("Ремонт (S11) нужен", "Ремонт нужен"),
        ("Код F08, проверить", "Код Дизельная топливоподача, проверить"),
        ("Без кодов", "Без кодов"),
        ("**Важно:** проверить `зазор`", "Важно: проверить зазор"),
        ("## Проверки\n- __зазор__", "Проверки\n- зазор"),
    ],
)
def test_codes_are_removed_by_the_code(text, clean):
    assert clean_codes(text, TEXTS) == clean


def test_verdict_text_has_no_codes_and_no_regeneration_is_needed():
    text = json.dumps(
        json.loads(VERDICT_JSON) | {"causes": ["Неисправность F08 (S11)"], "risks": ["Износ S10"]},
        ensure_ascii=False,
    )
    llm = ScriptedLlm(say("не нужен"))
    result = AgentResult(text=text, steps=3, new_messages=MESSAGES, conversation=[])

    final = asyncio.run(finalize_verdict(result, llm, TEXTS, facts_of(MESSAGES)))

    agent = final.verdict["agent"]
    assert agent["causes"] == ["Неисправность Дизельная топливоподача"]
    assert agent["risks"] == ["Износ"] and llm.requests == []


def verdict_text(**changes) -> str:
    return json.dumps(json.loads(VERDICT_JSON) | changes, ensure_ascii=False)


def make(text, fixes=None):
    return make_verdict(
        text, [diagnostics("S11"), search()], TEXTS, facts_of([diagnostics("S11")]), None, fixes,
        PlainLanguageConfig(max_items=2, max_item_length=20, terms={}),
    )  # fmt: skip


def test_too_long_item_or_list_is_an_invalid_answer():
    with pytest.raises(InvalidVerdict, match="слишком длинные поля: causes"):
        make(verdict_text(causes=["а" * 21]))
    with pytest.raises(InvalidVerdict, match="слишком длинные поля: signs"):
        make(verdict_text(signs=["один", "два", "три"]))


def test_after_regeneration_the_extra_is_dropped_by_the_code():
    fixes: list[str] = []

    result = make(verdict_text(causes=["короткая", "а" * 21], signs=["1", "2", "3"]), fixes)

    assert result.agent.causes == ["короткая"] and result.agent.signs == ["1", "2"]
    assert len(fixes) == 1 and fixes[0].startswith("сокращены поля")


def test_chat_answer_has_no_codes_and_no_regeneration():
    hook, _alerts, _cited = make_hook()
    result = AgentResult(text="Это F08 (S11), проверьте", steps=1, new_messages=[], conversation=[])
    llm = ScriptedLlm(say("не нужен"))

    final = asyncio.run(finalize_chat(result, llm, TEXTS, hook))

    assert final.text == "Это Дизельная топливоподача, проверьте" and llm.requests == []
