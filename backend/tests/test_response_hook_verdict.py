import asyncio
import json

import pytest
import yaml

from app.agent.context import SessionFacts
from app.agent.loop import AgentResult
from app.agent.quantities import UnitTable
from app.agent.verdict import (
    HookViolation,
    VerdictRejected,
    finalize_verdict,
    make_verdict,
)
from app.config.loader import CONFIG_DIR
from app.config.texts import load_texts
from app.config.units import UnitsConfig
from app.hooks.response import ResponseHook
from tests.agent_fixtures import ScriptedLlm, say
from tests.rules_fixtures import DIESEL_236, stored

TEXTS, _ = load_texts()
INSUFFICIENT = TEXTS["hook.insufficient"]
UNITS = UnitTable(
    UnitsConfig.model_validate(
        yaml.safe_load((CONFIG_DIR / "units.yaml").read_text(encoding="utf-8"))
    )
)
FRAGMENT = "Давление масла на холостом ходу не менее 0.5 MPa, зазор 0,15 mm."


class SpyAlerts:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def hook_denied(self, text: str) -> None:
        self.texts.append(text)


def make_hook():
    cited: list[list[str]] = []
    alerts = SpyAlerts()
    return ResponseHook(UNITS, alerts, cited.append, INSUFFICIENT), alerts, cited


def blocks(**changes) -> str:
    data = {
        "observations": ["Жёсткая работа"],
        "hypotheses": ["Топливоподача"],
        "checks": ["Проверить давление масла: не менее 0,5 МПа"],
        "repair": ["Дефектовка"],
        "sources": [{"document": "ЯМЗ-236М2", "page": 12}],
        "limitations": [],
    }
    return json.dumps({**data, **changes}, ensure_ascii=False)


def diagnostics(scenario="S11", status="anomaly") -> dict:
    data = {
        "constraints": {
            "action_text": f"Действие {scenario}",
            "ticket": "offer",
            "urgency": "medium",
        },
        "ml": {"status": status, "anomaly_type": "F08"},
    }
    return {"role": "tool", "tool_call_id": "c1", "content": json.dumps(data, ensure_ascii=False)}


def search(text=FRAGMENT, document="ЯМЗ-236М2", page=12) -> dict:
    passages = [{"document": document, "page": page, "text": text}]
    return {"role": "tool", "tool_call_id": "c2", "content": json.dumps({"passages": passages})}


def result(text: str, messages=None) -> AgentResult:
    messages = messages if messages is not None else [diagnostics(), search()]
    return AgentResult(text=text, steps=3, new_messages=messages, conversation=list(messages))


def facts_of(scenario="S11") -> SessionFacts:
    return SessionFacts(DIESEL_236, scenario=stored(scenario))


def finalize(first: str, *repairs: str, messages=None, scenario="S11"):
    hook, alerts, cited = make_hook()
    llm = ScriptedLlm(*(say(r) for r in repairs or ("{}",)))
    if messages is None:
        messages = [diagnostics(scenario), search()]
    outcome = asyncio.run(
        finalize_verdict(result(first, messages), llm, TEXTS, facts_of(scenario), hook)
    )
    return outcome, llm, alerts, cited


def test_number_confirmed_by_cited_fragment_passes_and_cites_documents():
    outcome, llm, alerts, cited = finalize(blocks())

    assert llm.requests == [] and alerts.texts == []
    assert outcome.verdict["agent"]["checks"] == ["Проверить давление масла: не менее 0,5 МПа"]
    assert cited == [["ЯМЗ-236М2"]]


def test_strict_mode_raises_for_number_not_in_cited_fragment():
    hook, _alerts, _cited = make_hook()

    with pytest.raises(HookViolation, match="checks"):
        make_verdict(
            blocks(checks=["Давление не менее 0,9 МПа"]),
            [diagnostics(), search()],
            TEXTS,
            facts_of(),
            hook,
        )


def test_violation_gets_one_regeneration_and_fixed_answer_is_used():
    bad = blocks(checks=["Давление не менее 0,9 МПа"])

    outcome, llm, alerts, _cited = finalize(bad, blocks())

    assert len(llm.requests) == 1
    assert "0.9 МПа" in llm.requests[0][0][-1]["content"]
    assert outcome.verdict["agent"]["checks"] == ["Проверить давление масла: не менее 0,5 МПа"]
    assert len(alerts.texts) == 1 and alerts.texts[0].startswith("Вердикт не прошёл хук")


def test_repeated_violation_replaces_only_the_violating_block():
    bad = blocks(checks=["Давление не менее 0,9 МПа"])

    outcome, llm, alerts, cited = finalize(bad, bad)

    agent = outcome.verdict["agent"]
    assert agent["checks"] == [INSUFFICIENT]
    assert agent["observations"] == ["Жёсткая работа"] and agent["repair"] == ["Дефектовка"]
    assert agent["sources"] == [{"document": "ЯМЗ-236М2", "page": 12}]
    assert len(llm.requests) == 1
    assert len(alerts.texts) == 2 and alerts.texts[1].startswith("Вердикт исправлен кодом")
    assert cited == [["ЯМЗ-236М2"]]


def test_several_violating_blocks_are_all_replaced():
    bad = blocks(checks=["0,9 МПа"], limitations=["Зазор 3 мм"])

    outcome, *_ = finalize(bad, bad)

    agent = outcome.verdict["agent"]
    assert agent["checks"] == [INSUFFICIENT] and agent["limitations"] == [INSUFFICIENT]
    assert agent["hypotheses"] == ["Топливоподача"]


def test_numbers_without_any_source_are_a_violation():
    # Без ссылок подтверждать число нечем; для S14 ссылки не требуются, но число — нужно
    bad = blocks(sources=[], checks=["Давление 0,5 МПа"])

    outcome, *_ = finalize(bad, bad, scenario="S14", messages=[diagnostics("S14"), search()])

    assert outcome.verdict["agent"]["checks"] == [INSUFFICIENT]


def test_unknown_sources_are_removed_after_regeneration_keeping_valid_ones():
    sources = [{"document": "ЯМЗ-236М2", "page": 12}, {"document": "ЗМЗ-5234.10", "page": 3}]
    bad = blocks(sources=sources)

    outcome, llm, alerts, cited = finalize(bad, bad)

    assert outcome.verdict["agent"]["sources"] == [{"document": "ЯМЗ-236М2", "page": 12}]
    assert len(llm.requests) == 1 and len(alerts.texts) == 2
    assert cited == [["ЯМЗ-236М2"]]


def test_anomaly_left_without_sources_is_rejected():
    bad = blocks(sources=[{"document": "ЗМЗ-5234.10", "page": 3}])

    hook, alerts, cited = make_hook()
    llm = ScriptedLlm(say(bad))

    with pytest.raises(VerdictRejected):
        asyncio.run(finalize_verdict(result(bad), llm, TEXTS, facts_of(), hook))
    assert cited == [] and len(alerts.texts) == 1


def test_without_hook_numbers_are_not_checked():
    outcome = asyncio.run(
        finalize_verdict(
            result(blocks(checks=["Давление не менее 0,9 МПа"])),
            ScriptedLlm(say("{}")),
            TEXTS,
            facts_of(),
        )
    )

    assert outcome.verdict["agent"]["checks"] == ["Давление не менее 0,9 МПа"]


def test_schema_error_is_not_a_hook_alert_but_still_gets_regeneration():
    outcome, llm, alerts, _cited = finalize("не json", blocks())

    assert len(llm.requests) == 1 and alerts.texts == []
    assert outcome.verdict["agent"]["observations"] == ["Жёсткая работа"]
