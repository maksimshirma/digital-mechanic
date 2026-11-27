import logging

import pytest

from app.rules.engine import PastCheck, ScenarioEngine
from tests.rules_fixtures import (
    DIESEL_236,
    DIESEL_536,
    PETROL_5234,
    PETROL_40905,
    S0001,
    S0011,
    S0021,
    S0061,
    S0062,
    S0063,
    S0079,
    S0087,
    S0132,
    S0159,
    S0178,
    S0187,
    S0189,
    S0190,
    check,
    repository_rules,
)


@pytest.fixture
def engine() -> ScenarioEngine:
    return ScenarioEngine(*repository_rules())


def past(engine: ScenarioEngine, card, *responses: dict) -> list[PastCheck]:
    """История по порядку записи -> новые сверху, каждая со своим результатом."""
    history: list[PastCheck] = []
    for response in responses:
        history.insert(0, PastCheck(response, engine.decide(response, card, history)))
    return history


def test_s0178_critical_code_with_low_confidence_gives_s16(engine):
    # F03, confidence 0.52, warning: уверенность опускается до низкой, S16 всё равно главный
    result = engine.decide(S0178, PETROL_40905, [])

    assert (result.scenario, result.base, result.urgency, result.ticket) == (
        "S16",
        "S14",
        "high",
        "offer",
    )
    assert result.modifiers == ("S16", "S15")


def test_s0063_repeat_with_low_confidence_gives_s14(engine):
    # S-0061 (F01) → сбой S-0062 → S-0063 (F01, 0.53, warning): база S14, S17 не применяется
    history = past(engine, DIESEL_536, S0061, S0062)

    result = engine.decide(S0063, DIESEL_536, history)

    assert (result.scenario, result.ticket, result.urgency) == ("S14", "offer", "medium")
    assert result.modifiers == ("S15",)


@pytest.mark.parametrize(
    ("response", "card"),
    [(S0079, DIESEL_536), (S0087, DIESEL_536), (S0132, PETROL_5234)],
)
def test_code_not_for_fuel_gives_s19(engine, response, card):
    result = engine.decide(response, card, [])

    assert (result.scenario, result.ticket, result.urgency) == ("S19", "offer", "medium")
    assert result.notify_chief is True
    assert result.action == "scenario.S19.action"


def test_s19_check_is_not_valid_and_not_defect(engine):
    [s19] = past(engine, DIESEL_536, S0079)

    assert not s19.is_valid()
    assert not s19.is_defect()


def test_repeated_f02_gives_s16_with_s17(engine):
    # S-0189 (F02) → S-0190 (F02) у одного ТС
    history = past(engine, PETROL_40905, S0189)

    result = engine.decide(S0190, PETROL_40905, history)

    assert (result.scenario, result.urgency) == ("S16", "high")
    assert result.modifiers == ("S16", "S17")


@pytest.mark.parametrize(("score", "ticket"), [(0.55, "offer"), (0.2, "offer_with_warning")])
def test_critical_code_gives_s16_at_any_score(engine, score, ticket):
    # Низкий score при высокой уверенности — база S13 вместо S12: предупреждение остаётся
    result = engine.decide(check("S-1", "anomaly", "F02", 0.8, score), DIESEL_236, [])

    assert (result.scenario, result.urgency, result.ticket) == ("S16", "high", ticket)


def test_s0159_critical_code_on_high_levels_gives_s16_over_s10(engine):
    result = engine.decide(S0159, PETROL_40905, [])

    assert (result.scenario, result.base) == ("S16", "S10")


def test_repeated_code_bumps_urgency(engine):
    history = past(engine, DIESEL_536, S0061)

    result = engine.decide(check("S-2", "anomaly", "F01", 0.75, 0.6), DIESEL_536, history)

    assert (result.scenario, result.base, result.urgency) == ("S17", "S11", "high")


def test_bump_keeps_high_high(engine):
    history = past(engine, DIESEL_236, check("S-1", "anomaly", "F01", 0.9, 0.9))

    result = engine.decide(check("S-2", "anomaly", "F01", 0.9, 0.9), DIESEL_236, history)

    assert (result.scenario, result.urgency) == ("S17", "high")


def test_repeat_on_s13_keeps_warning(engine):
    history = past(engine, DIESEL_236, check("S-1", "anomaly", "F01", 0.9, 0.6))

    result = engine.decide(check("S-2", "anomaly", "F01", 0.6, 0.6), DIESEL_236, history)

    assert (result.scenario, result.base, result.ticket, result.urgency) == (
        "S17",
        "S13",
        "offer_with_warning",
        "high",
    )


def test_repeat_needs_same_code_in_previous_valid_check(engine):
    history = past(engine, DIESEL_236, S0011, S0001)

    result = engine.decide(check("S-2", "anomaly", "F02", 0.9, 0.9), DIESEL_236, history)

    assert "S17" not in result.modifiers


def test_previous_s14_is_not_a_repeat(engine):
    history = past(engine, DIESEL_236, check("S-1", "anomaly", "F01", 0.3, 0.9))

    result = engine.decide(check("S-2", "anomaly", "F01", 0.9, 0.9), DIESEL_236, history)

    assert result.scenario == "S10"


def test_normal_after_defect_in_window_gives_s02(engine):
    history = past(engine, DIESEL_536, S0061, S0062)

    result = engine.decide(S0187, DIESEL_536, history)

    assert (result.scenario, result.ticket, result.urgency) == ("S02", "none", None)


def test_normal_with_defect_outside_window_gives_s00(engine):
    # Окно 5 вместе с текущей: дефект шестой с конца не учитывается
    history = past(engine, DIESEL_536, S0061, S0001, S0001, S0001, S0001)

    assert engine.decide(S0187, DIESEL_536, history).scenario == "S00"


def test_normal_after_s14_gives_s00(engine):
    history = past(engine, DIESEL_236, S0021)

    assert engine.decide(S0001, DIESEL_236, history).scenario == "S00"


def test_no_manual_data_gives_s20(engine):
    calls = []

    def search(engine_model: str, title: str) -> bool:
        calls.append((engine_model, title))
        return False

    result = engine.decide(S0061, DIESEL_536, [], search)

    assert calls == [("ЯМЗ-536", "узел F01")]
    assert (result.scenario, result.base, result.ticket, result.urgency) == (
        "S20",
        "S11",
        "offer",
        "medium",
    )


def test_manual_data_found_keeps_base(engine):
    assert engine.decide(S0061, DIESEL_536, [], lambda *_: True).scenario == "S11"


def test_critical_code_without_manual_data_keeps_s16_applied(engine):
    result = engine.decide(S0159, PETROL_40905, [], lambda *_: False)

    assert (result.scenario, result.urgency) == ("S20", "high")
    assert result.modifiers == ("S20", "S16")


def test_search_failure_skips_s20_and_logs(engine, caplog):
    def broken(engine_model: str, title: str) -> bool:
        raise RuntimeError("индекс недоступен")

    with caplog.at_level(logging.ERROR, logger="app.rules.engine"):
        result = engine.decide(S0061, DIESEL_536, [], broken)

    assert result.scenario == "S11"
    assert "поиск для S20 не удался" in caplog.text


def test_no_s20_for_low_confidence(engine):
    calls = []

    engine.decide(check("S-1", "anomaly", "F01", 0.3, 0.9), DIESEL_236, [], calls.append)

    assert calls == []


def test_without_search_s20_is_not_checked(engine):
    assert engine.decide(S0061, DIESEL_536, []).scenario == "S11"
