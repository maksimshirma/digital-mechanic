import pytest

from app.adapters.ml_contract import contract_violations
from tests.fake_service import FakeService, reply
from tests.test_ml_adapter import diagnose

ANOMALY = {
    "vehicle_id": "M333YK47",
    "session_id": "S-0005",
    "status": "anomaly",
    "anomaly_type": "F08",
    "anomaly_title": "Дизельная топливоподача",
    "anomaly_score": 0.76,
    "confidence": 0.73,
    "signal_quality": "good",
    "description": "Жёсткая работа",
    "model_version": "mock-v1",
}
NORMAL = {
    **ANOMALY,
    "status": "normal",
    "anomaly_type": None,
    "anomaly_title": None,
    "anomaly_score": 0.05,
}
CHECK_FAILED = {
    **ANOMALY,
    "status": "check_failed",
    "anomaly_type": None,
    "anomaly_title": None,
    "anomaly_score": None,
    "confidence": None,
    "signal_quality": "bad",
}


def violations(**changes) -> list[str]:
    return contract_violations({**ANOMALY, **changes}, "M333YK47", "S-0005")


@pytest.mark.parametrize("body", [ANOMALY, NORMAL, CHECK_FAILED])
def test_valid_responses_have_no_violations(body):
    assert contract_violations(body, "M333YK47", "S-0005") == []


def test_anomaly_without_code_is_a_violation():
    assert violations(anomaly_type=None) == ["anomaly без anomaly_type"]


def test_ids_must_match_the_request():
    assert len(violations(vehicle_id="P456AT178")) == 1
    assert len(violations(session_id="S-0001")) == 1
    assert len(violations(vehicle_id="P456AT178", session_id="S-0001")) == 2


@pytest.mark.parametrize("code", ["F00", "F15", "X01", "f08", 8])
def test_code_outside_f01_f14_is_a_violation(code):
    assert any("вне F01–F14" in line for line in violations(anomaly_type=code))


def test_unknown_status_and_signal_quality_are_violations():
    assert any("status" in line for line in violations(status="broken"))
    assert any("signal_quality" in line for line in violations(signal_quality="great"))


@pytest.mark.parametrize("field", ["anomaly_score", "confidence"])
@pytest.mark.parametrize("value", [-0.1, 1.1, "0.5", True])
def test_score_and_confidence_outside_0_1_are_violations(field, value):
    assert any(field in line for line in violations(**{field: value}))


def test_normal_with_code_is_a_violation():
    assert any("normal с anomaly_type" in line for line in violations(status="normal"))


@pytest.mark.parametrize("field", ["anomaly_score", "confidence"])
def test_check_failed_with_score_or_confidence_is_a_violation(field):
    body = {**CHECK_FAILED, field: 0.5}
    assert contract_violations(body, "M333YK47", "S-0005") == [f"check_failed с {field}"]


def test_anomaly_with_low_score_and_extra_fields_are_not_violations():
    assert violations(anomaly_score=0.2, extra_field="x", model_version="mock-v2") == []


def test_violations_accumulate():
    lines = violations(anomaly_type=None, signal_quality="x", confidence=2)
    assert len(lines) == 3


def test_adapter_gives_s41_with_violations_for_anomaly_without_code():
    result, sleeps = diagnose(FakeService(reply(200, {**ANOMALY, "anomaly_type": None})))

    assert result.scenario == "S41"
    assert result.details["violations"] == ["anomaly без anomaly_type"]
    assert sleeps == []


def test_adapter_gives_s41_for_vehicle_id_not_from_request():
    result, _ = diagnose(FakeService(reply(200, {**ANOMALY, "vehicle_id": "P456AT178"})))

    assert result.scenario == "S41"
    assert "vehicle_id" in result.details["violations"][0]


def test_adapter_returns_valid_response_with_extra_field_and_low_score():
    body = {**ANOMALY, "anomaly_score": 0.2, "extra": 1}

    result, _ = diagnose(FakeService(reply(200, body)))

    assert result.value == body
