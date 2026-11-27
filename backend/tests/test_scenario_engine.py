import pytest

from app.adapters.result import Failure, FailureScenario
from app.rules.engine import ScenarioEngine
from tests.rules_fixtures import (
    CONTRACT_EXAMPLE,
    DIESEL_236,
    DIESEL_536,
    S0001,
    S0003,
    S0021,
    S0059,
    S0061,
    check,
    edited_rules,
    repository_rules,
)


@pytest.fixture
def engine() -> ScenarioEngine:
    return ScenarioEngine(*repository_rules())


def test_contract_example_gives_s11(engine):
    result = engine.decide(CONTRACT_EXAMPLE, DIESEL_236, [])

    assert (result.scenario, result.ticket, result.urgency) == ("S11", "offer", "medium")
    assert result.modifiers == ()
    assert result.action == "scenario.S11.action"


def test_normal_good_signal_gives_s00(engine):
    result = engine.decide(S0001, DIESEL_236, [])

    assert (result.scenario, result.ticket, result.urgency) == ("S00", "none", None)


def test_check_failed_gives_s30(engine):
    result = engine.decide(S0003, DIESEL_236, [])

    assert (result.scenario, result.base, result.ticket) == ("S30", "S30", "none")


@pytest.mark.parametrize("scenario", list(FailureScenario))
def test_failure_gives_its_scenario(engine, scenario):
    result = engine.decide(Failure(scenario, "сбой"), DIESEL_236, [])

    assert (result.scenario, result.ticket, result.urgency) == (scenario.value, "none", None)
    assert result.action == f"scenario.{scenario.value}.action"


def test_limit_exceeded_is_s44():
    assert FailureScenario.LIMIT_EXCEEDED.value == "S44"


def test_lower_bound_belongs_to_level(engine):
    # S-0059: confidence ровно 0.70 — высокая, score 0.88 — высокий
    result = engine.decide(S0059, DIESEL_536, [])

    assert (result.scenario, result.ticket, result.urgency) == ("S10", "offer", "high")


def test_high_confidence_medium_score_gives_s11(engine):
    assert engine.decide(S0061, DIESEL_536, []).scenario == "S11"


@pytest.mark.parametrize(("score", "urgency"), [(0.85, "high"), (0.6, "medium"), (0.3, "low")])
def test_medium_confidence_gives_s13_by_score(engine, score, urgency):
    result = engine.decide(check("S-1", "anomaly", "F01", 0.6, score), DIESEL_236, [])

    assert (result.scenario, result.ticket, result.urgency) == (
        "S13",
        "offer_with_warning",
        urgency,
    )


def test_low_confidence_gives_s14(engine):
    result = engine.decide(check("S-1", "anomaly", "F01", 0.4, 0.9), DIESEL_236, [])

    assert (result.scenario, result.ticket, result.urgency) == ("S14", "offer", "medium")


def test_warning_lowers_confidence_one_level(engine):
    # S-0021: confidence 0.66 средняя, warning опускает до низкой — S14
    result = engine.decide(S0021, DIESEL_236, [])

    assert (result.scenario, result.base, result.modifiers) == ("S14", "S14", ("S15",))


def test_warning_with_high_confidence_gives_s13(engine):
    result = engine.decide(check("S-1", "anomaly", "F01", 0.9, 0.9, "warning"), DIESEL_236, [])

    assert (result.scenario, result.modifiers, result.urgency) == ("S13", ("S15",), "high")


def test_warning_keeps_low_confidence_low(engine):
    result = engine.decide(check("S-1", "anomaly", "F01", 0.3, 0.9, "warning"), DIESEL_236, [])

    assert result.scenario == "S14"


def test_threshold_change_in_yaml_changes_result(tmp_path):
    rules = edited_rules(tmp_path, "scenarios.yaml", "score: {high: 0.80", "score: {high: 0.75")

    result = ScenarioEngine(*rules).decide(CONTRACT_EXAMPLE, DIESEL_236, [])

    assert result.scenario == "S10"


def test_s13_result_carries_ticket_warning_key(engine):
    result = engine.decide(check("S-1", "anomaly", "F01", 0.6, 0.6), DIESEL_236, [])

    assert result.ticket_warning == "scenario.S13.ticket_warning"
    assert result.to_dict()["ticket_warning"] == "scenario.S13.ticket_warning"


def test_other_scenarios_have_no_ticket_warning(engine):
    s10 = engine.decide(check("S-1", "anomaly", "F01", 0.9, 0.9), DIESEL_236, [])
    s14 = engine.decide(check("S-2", "anomaly", "F01", 0.4, 0.9), DIESEL_236, [])

    assert s10.ticket_warning is None and s14.ticket_warning is None


def test_s13_after_warning_modifier_keeps_ticket_warning(engine):
    # S15 понижает уверенность до средней: главным остаётся S15-прозрачный, итог S13
    result = engine.decide(check("S-1", "anomaly", "F01", 0.9, 0.9, "warning"), DIESEL_236, [])

    assert result.scenario == "S13" and result.ticket_warning == "scenario.S13.ticket_warning"


def test_stored_result_without_ticket_warning_still_loads():
    from app.rules.result import ScenarioResult

    old = {
        "scenario": "S10",
        "base": "S10",
        "modifiers": [],
        "action": "scenario.S10.action",
        "ticket": "offer",
        "urgency": "high",
        "notify_chief": False,
    }

    assert ScenarioResult.from_dict(old).ticket_warning is None
