import asyncio
import json
from dataclasses import replace

import pytest

from app.agent.context import SessionFacts
from app.agent.loop import AgentResult
from app.agent.verdict import (
    InvalidVerdict,
    VerdictRejected,
    finalize_verdict,
    make_verdict,
    parse_blocks,
)
from app.config.texts import load_texts
from tests.agent_fixtures import VERDICT_JSON, ScriptedLlm, ml_body, say
from tests.rules_fixtures import DIESEL_236, stored

TEXTS, _ = load_texts()


def diagnostics(scenario: str, status="anomaly", urgency="medium", **extra) -> dict:
    data = {
        "constraints": {
            "action_text": f"Действие {scenario}",
            "ticket": "offer",
            "urgency": urgency,
        }
    }
    # Сбой внешней системы приходит без ответа ML
    data.update(extra or {"ml": {"status": status, "anomaly_type": "F08"}})
    # Код сценария модель не видит: он лежит рядом с сообщением и идёт в вердикт через `facts`
    return {
        "role": "tool",
        "tool_call_id": "c1",
        "content": json.dumps(data, ensure_ascii=False),
        "scenario_code": scenario,
        "urgency": urgency,
    }


def facts_of(messages) -> SessionFacts | None:
    for message in messages:
        if "scenario_code" in message:
            result = replace(stored(message["scenario_code"]), urgency=message["urgency"])
            return SessionFacts(DIESEL_236, scenario=result)
    return None


def search(document="ЯМЗ-236М2", page=12) -> dict:
    passages = [{"document": document, "page": page, "text": "т"}]
    return {"role": "tool", "tool_call_id": "c2", "content": json.dumps({"passages": passages})}


def verdict(text=VERDICT_JSON, messages=None, facts=None):
    messages = messages if messages is not None else [diagnostics("S11"), search()]
    return make_verdict(text, messages, TEXTS, facts or facts_of(messages))


def test_code_block_comes_from_scenario_and_agent_blocks_from_model():
    result = verdict()

    assert result.code.status == "yellow" and not hasattr(result.code, "scenario")
    assert result.code.action == "Действие S11" and result.code.urgency == "medium"
    assert result.agent.observations == ["Жёсткая работа"]
    assert result.agent.hypotheses == ["Топливоподача"]
    assert result.agent.checks == ["Проверить форсунки"]
    assert result.agent.repair == ["Дефектовка"]
    assert result.agent.sources[0].document == "ЯМЗ-236М2" and result.agent.sources[0].page == 12
    assert result.agent.limitations == []


@pytest.mark.parametrize(
    ("messages", "color"),
    [
        ([diagnostics("S10", urgency="high"), search()], "red"),
        ([diagnostics("S00", status="normal", urgency=None)], "green"),
        ([diagnostics("S30", status="check_failed", urgency=None)], "gray"),
        ([diagnostics("S42", urgency=None, failure={"reason": "ML"})], "gray"),
        ([diagnostics("S14", urgency=None)], "gray"),
    ],
)
def test_status_color_follows_scenario_result(messages, color):
    text = VERDICT_JSON if any("passages" in m["content"] for m in messages) else "{}"

    assert verdict(text, messages).code.status == color


def test_model_cannot_set_code_block_fields():
    text = json.dumps({"status": "green", "observations": []})

    with pytest.raises(InvalidVerdict, match="не по схеме"):
        verdict(text)


@pytest.mark.parametrize("text", ["не json", "[]", '{"observations": "строка"}'])
def test_invalid_model_answer_is_not_a_verdict(text):
    with pytest.raises(InvalidVerdict):
        verdict(text)


def test_fenced_json_is_accepted():
    assert parse_blocks(f"```json\n{VERDICT_JSON}\n```").observations == ["Жёсткая работа"]


def test_anomaly_needs_at_least_one_reference():
    text = json.dumps({"observations": ["x"]})

    with pytest.raises(InvalidVerdict, match="хотя бы одна ссылка"):
        verdict(text)


@pytest.mark.parametrize("scenario", ["S14", "S19", "S20"])
def test_scenarios_without_manual_data_need_no_reference(scenario):
    text = json.dumps({"limitations": ["данных недостаточно"]})

    assert verdict(text, [diagnostics(scenario, urgency=None)]).agent.sources == []


def test_normal_check_needs_no_reference():
    assert verdict("{}", [diagnostics("S00", status="normal", urgency=None)]).code.status == "green"


def test_sources_must_come_from_search_results_of_the_cycle():
    with pytest.raises(InvalidVerdict, match="вне результатов поиска"):
        verdict(messages=[diagnostics("S11"), search(page=99)])


def test_repeat_warning_is_unwrapped_when_reading_observations():
    wrapped = search()
    wrapped["content"] = json.dumps({"warning": "повтор", "result": json.loads(wrapped["content"])})

    assert verdict(messages=[diagnostics("S11"), wrapped]).agent.sources


def test_without_diagnostics_in_cycle_scenario_comes_from_session_facts():
    facts = SessionFacts(DIESEL_236, check=ml_body(), scenario=stored("S11"))

    result = verdict(messages=[search()], facts=facts)

    assert result.code.action.startswith("Отклонение")
    assert not hasattr(result.code, "scenario")


@pytest.mark.parametrize(
    ("scenario", "retry_record", "subscription_limit"),
    [
        ("S11", False, False),
        ("S30", True, False),
        ("S40", True, False),
        ("S41", True, False),
        ("S42", True, False),
        ("S43", False, False),
        ("S44", False, True),
    ],
)
def test_code_block_carries_flags_instead_of_scenario(scenario, retry_record, subscription_limit):
    failure = scenario in {"S30", "S40", "S41", "S42", "S43", "S44"}
    extra = {"failure": {"reason": "x"}} if failure else {}

    result = verdict(messages=[diagnostics(scenario, **extra), search()])

    code = result.code.model_dump()
    assert "scenario" not in code
    assert (code["retry_record"], code["subscription_limit"]) == (retry_record, subscription_limit)


def test_no_check_at_all_is_not_a_verdict():
    with pytest.raises(InvalidVerdict, match="run_diagnostics"):
        verdict(messages=[search()])


MESSAGES = [diagnostics("S11"), search()]


def result_with(text: str) -> AgentResult:
    return AgentResult(
        text=text,
        steps=3,
        new_messages=MESSAGES,
        conversation=[{"role": "user", "content": "кнопка"}],
    )


def test_finalize_puts_verdict_into_result():
    llm = ScriptedLlm(say("не нужен"))

    final = asyncio.run(finalize_verdict(result_with(VERDICT_JSON), llm, TEXTS, facts_of(MESSAGES)))

    assert "scenario" not in final.verdict["code"]
    assert final.text == "Действие S11"
    assert llm.requests == []  # исправление не понадобилось


def test_invalid_answer_gets_one_repair_pass_without_tools():
    llm = ScriptedLlm(say(VERDICT_JSON))

    final = asyncio.run(
        finalize_verdict(result_with("просто текст"), llm, TEXTS, facts_of(MESSAGES))
    )

    assert final.verdict is not None
    messages, tools = llm.requests[0]
    assert tools is None
    assert "Ответ не прошёл проверку" in messages[-1]["content"]


def test_second_invalid_answer_is_rejected_and_never_returned():
    llm = ScriptedLlm(say("опять не json"))

    with pytest.raises(VerdictRejected) as error:
        asyncio.run(finalize_verdict(result_with("просто текст"), llm, TEXTS, facts_of(MESSAGES)))

    assert error.value.message == "Не удалось сформировать вердикт, повторите."
    assert len(llm.requests) == 1
