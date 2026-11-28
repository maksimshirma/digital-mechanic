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
    ml = {"status": status, "anomaly_type": "F08", "anomaly_title": "Форсунки", "confidence": 0.73}
    data.update(extra or {"ml": ml})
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


def test_anomaly_has_code_block_from_scenario_and_agent_fields_from_model():
    result = verdict()

    assert result.code.kind == "anomaly" and result.code.status == "yellow"
    assert not hasattr(result.code, "scenario")
    assert result.code.headline == "Выявлено отклонение в работе двигателя: Форсунки."
    assert result.code.title == "Форсунки" and result.code.urgency == "medium"
    assert result.code.confidence == 73 and not result.code.low_confidence
    agent = result.agent
    assert agent.signs == ["Жёсткая работа"] and agent.causes == ["Топливоподача"]
    assert agent.risks == ["Износ"] and agent.usage == ["Ехать можно"]
    assert agent.repair == ["Проверить форсунки"]
    assert agent.sources[0].document == "ЯМЗ-236М2" and agent.sources[0].page == 12
    assert agent.limitations == [TEXTS["verdict.no_data"]]


def test_title_falls_back_to_fault_dictionary_without_a_code_in_text():
    ml = {"status": "anomaly", "anomaly_type": "F08", "anomaly_title": "", "confidence": 0.7}
    messages = [diagnostics("S11", ml=ml), search()]

    code = verdict(messages=messages).code

    assert code.title == TEXTS["fault.F08"] and "F08" not in code.headline


@pytest.mark.parametrize(
    ("messages", "kind", "color"),
    [
        ([diagnostics("S10", urgency="high"), search()], "anomaly", "red"),
        ([diagnostics("S11"), search()], "anomaly", "yellow"),
        ([diagnostics("S00", status="normal", urgency=None)], "normal", "green"),
        ([diagnostics("S30", status="check_failed", urgency=None)], "failed", "gray"),
        ([diagnostics("S42", urgency=None, failure={"reason": "ML"})], "failed", "gray"),
        ([diagnostics("S14", urgency=None)], "insufficient", "gray"),
        ([diagnostics("S19", urgency=None)], "insufficient", "gray"),
        ([diagnostics("S20", urgency=None)], "insufficient", "gray"),
    ],
)
def test_kind_and_color_come_from_code(messages, kind, color):
    texts = {
        "normal": '{"recommendations": ["Можно"]}',
        "anomaly": VERDICT_JSON,
        "insufficient": "{}",
        "failed": "не читается",
    }

    result = verdict(texts[kind], messages)

    assert (result.code.kind, result.code.status) == (kind, color)


@pytest.mark.parametrize(
    ("kind", "fields"),
    [
        ("normal", {"recommendations", "limitations", "sources"}),
        ("anomaly", {"signs", "causes", "risks", "usage", "repair", "limitations", "sources"}),
        ("insufficient", {"limitations"}),
        ("failed", set()),
    ],
)
def test_every_kind_has_its_full_set_of_fields(kind, fields):
    messages = {
        "normal": [diagnostics("S00", status="normal", urgency=None)],
        "anomaly": [diagnostics("S11"), search()],
        "insufficient": [diagnostics("S20", urgency=None)],
        "failed": [diagnostics("S30", status="check_failed", urgency=None)],
    }[kind]
    text = VERDICT_JSON if kind == "anomaly" else "{}"

    agent = verdict(text, messages).agent.model_dump()

    assert set(agent) == fields
    assert all(agent[name] for name in fields if name != "sources")


def test_empty_field_says_there_is_no_data():
    result = verdict("{}", [diagnostics("S00", status="normal", urgency=None)])

    assert result.agent.recommendations == [TEXTS["verdict.no_data"]]
    assert result.agent.sources == []


def test_confidence_is_ml_confidence_in_percent_and_low_one_is_flagged():
    ml = {"status": "anomaly", "anomaly_type": "F02", "anomaly_title": "Масло", "confidence": 0.41}
    # S16 главный, базовый S14: уверенность низкая, вывод есть
    messages = [diagnostics("S16", urgency="high", ml=ml), search()]
    facts = SessionFacts(DIESEL_236, scenario=replace(stored("S16"), base="S14", urgency="high"))

    code = verdict(messages=messages, facts=facts).code

    assert code.confidence == 41 and code.low_confidence and code.kind == "anomaly"


def test_failed_verdict_ignores_the_model_text_and_has_no_fields():
    messages = [diagnostics("S30", status="check_failed", urgency=None)]

    result = verdict("модель написала не json", messages)

    assert result.code.kind == "failed" and result.code.retry_record
    assert result.code.confidence is None and result.agent.model_dump() == {}


def test_model_cannot_set_code_block_fields():
    text = json.dumps({"status": "green", "signs": []})

    with pytest.raises(InvalidVerdict, match="не по схеме"):
        verdict(text)


@pytest.mark.parametrize("text", ["не json", "[]", '{"signs": "строка"}'])
def test_invalid_model_answer_is_not_a_verdict(text):
    with pytest.raises(InvalidVerdict):
        verdict(text)


def test_fenced_json_is_accepted():
    assert parse_blocks(f"```json\n{VERDICT_JSON}\n```", "anomaly").signs == ["Жёсткая работа"]


def test_fields_of_another_kind_are_not_a_valid_answer():
    with pytest.raises(InvalidVerdict, match="не по схеме"):
        verdict('{"recommendations": ["x"]}')


def test_anomaly_needs_at_least_one_reference():
    text = json.dumps({"signs": ["x"]})

    with pytest.raises(InvalidVerdict, match="хотя бы одна ссылка"):
        verdict(text)


@pytest.mark.parametrize("scenario", ["S14", "S19", "S20"])
def test_scenarios_without_manual_data_need_no_reference(scenario):
    text = json.dumps({"limitations": ["данных недостаточно"]})

    assert verdict(text, [diagnostics(scenario, urgency=None)]).code.kind == "insufficient"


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

    assert result.code.kind == "anomaly" and result.code.headline.startswith("Выявлено отклонение")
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
    assert final.text == "Выявлено отклонение в работе двигателя: Форсунки."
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


def test_model_sees_the_kind_in_constraints_of_session_facts():
    from datetime import date

    from app.agent.context import facts_text

    facts = SessionFacts(DIESEL_236, check=ml_body(), scenario=stored("S11"))

    text = facts_text(facts, date(2026, 1, 1), TEXTS)

    assert '"kind": "anomaly"' in text and "S11" not in text


def test_usage_without_an_answer_in_the_manual_says_there_is_no_data():
    text = json.loads(VERDICT_JSON) | {"usage": []}

    result = verdict(json.dumps(text))

    assert result.agent.usage == [TEXTS["verdict.no_data"]]


def test_insufficient_with_a_named_fault_shows_its_kind_and_signs():
    ml = {
        "status": "anomaly",
        "anomaly_type": "F08",
        "anomaly_title": "Форсунки (S14)",
        "confidence": 0.48,
        "description": "Стук на холостом ходу, F08",
    }
    messages = [diagnostics("S14", urgency=None, ml=ml)]

    code = verdict("{}", messages).code

    assert code.kind == "insufficient" and code.status == "gray"
    assert code.title == "Форсунки"
    assert (
        code.headline == "Данных недостаточно для вывода. Предполагаемая неисправность: Форсунки."
    )
    assert code.description == "Стук на холостом ходу, Дизельная топливоподача"
    assert code.confidence == 48


def test_insufficient_without_a_named_fault_has_no_kind_and_signs():
    ml = {"status": "check_failed", "confidence": None, "description": "Запись отбракована"}

    code = verdict("{}", [diagnostics("S19", urgency=None, ml=ml)]).code

    assert code.kind == "insufficient"
    assert code.title is None and code.description is None
    assert code.headline == "Данных недостаточно для вывода."
