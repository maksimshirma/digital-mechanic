import asyncio

import pytest

from app.adapters.ml import HttpMlAdapter
from app.adapters.ports import MlAdapter
from app.adapters.result import Failure, FailureScenario, Ok
from app.config.external_services import ServiceTimeouts
from tests.fake_service import FakeService, refused, reply, timeout

ML_TIMEOUTS = ServiceTimeouts(timeout_s=10, retries=2, retry_delay_s=1)
NORMAL = {
    "vehicle_id": "M333YK47",
    "session_id": "S-0005",
    "status": "normal",
    "anomaly_type": None,
    "anomaly_title": None,
    "anomaly_score": 0.05,
    "confidence": 0.81,
    "signal_quality": "good",
    "description": "Признаков неисправности в записи не найдено",
    "model_version": "mock-v1",
}


def diagnose(service: FakeService, timeouts: ServiceTimeouts = ML_TIMEOUTS):
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def run():
        async with service.client() as client:
            adapter = HttpMlAdapter(client, timeouts, fake_sleep)
            return await adapter.diagnose("M333YK47", "S-0005")

    return asyncio.run(run()), sleeps


def test_adapter_satisfies_the_interface():
    assert isinstance(HttpMlAdapter(FakeService().client(), ML_TIMEOUTS), MlAdapter)


@pytest.mark.parametrize(
    ("step", "scenario"),
    [
        (reply(404), "S40"),
        (reply(422), "S41"),
        (timeout(), "S42"),
        (reply(500), "S42"),
    ],
)
def test_404_422_timeout_500_give_s40_s41_s42_s42(step, scenario):
    result, _ = diagnose(FakeService(step))

    assert isinstance(result, Failure)
    assert result.scenario == scenario


def test_400_gives_s41():
    result, _ = diagnose(FakeService(reply(400, "bad utf-8")))

    assert result.scenario is FailureScenario.BAD_RESPONSE
    assert result.details == {"status_code": 400, "body": "bad utf-8"}


def test_refused_connection_after_retries_gives_s42():
    service = FakeService(refused())

    result, sleeps = diagnose(service)

    assert result.scenario is FailureScenario.ML_UNAVAILABLE
    assert len(service.requests) == 3
    assert sleeps == [1, 2]


def test_timeout_is_retried_twice_with_pauses_1s_and_2s():
    service = FakeService(timeout())

    result, sleeps = diagnose(service)

    assert result.scenario is FailureScenario.ML_UNAVAILABLE
    assert len(service.requests) == 3
    assert sleeps == [1, 2]


@pytest.mark.parametrize("step", [reply(400), reply(404), reply(422), reply(401)])
def test_client_errors_are_not_retried(step):
    service = FakeService(step)

    _, sleeps = diagnose(service)

    assert len(service.requests) == 1
    assert sleeps == []


def test_recovery_on_retry_returns_the_response_with_both_attempts():
    service = FakeService(reply(503), reply(200, NORMAL))

    result, sleeps = diagnose(service)

    assert isinstance(result, Ok)
    assert result.value == NORMAL
    assert [a.outcome for a in result.attempts] == ["503", "200"]
    assert sleeps == [1]


def test_result_carries_attempts_with_outcome_and_time():
    result, _ = diagnose(FakeService(timeout(), reply(500), refused()))

    assert [a.outcome for a in result.attempts] == ["таймаут", "500", "отказ в соединении"]
    assert all(a.at.tzinfo is not None for a in result.attempts)
    assert result.attempts == tuple(sorted(result.attempts, key=lambda a: a.at))


def test_no_retries_configured_means_one_attempt():
    service = FakeService(reply(500))

    result, sleeps = diagnose(service, ServiceTimeouts(timeout_s=10, retries=0, retry_delay_s=0))

    assert result.scenario is FailureScenario.ML_UNAVAILABLE
    assert len(service.requests) == 1
    assert sleeps == []


def test_request_is_post_diagnose_with_ids_and_configured_timeout():
    service = FakeService(reply(200, NORMAL))

    diagnose(service)

    request = service.requests[0]
    assert (request.method, request.url.path) == ("POST", "/diagnose")
    assert request.content == b'{"vehicle_id":"M333YK47","session_id":"S-0005"}'
    assert request.extensions["timeout"]["read"] == 10


def test_non_json_200_gives_s41():
    result, _ = diagnose(FakeService(reply(200, "<html>")))

    assert result.scenario is FailureScenario.BAD_RESPONSE


def test_ml_url_comes_from_settings_without_code_changes():
    from fastapi.testclient import TestClient

    from app.main import app, config

    with TestClient(app):
        client = app.state.adapters.ml._client
        assert str(client.base_url).rstrip("/") == str(config.settings.mock_ml_url).rstrip("/")
        assert app.state.adapters.ml._timeouts.retries == 2
