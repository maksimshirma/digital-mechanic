import asyncio
import json
import logging

import pytest

from app.adapters.ports import ToirAdapter
from app.adapters.result import Failure, FailureScenario, Ok
from app.adapters.toir import HttpToirAdapter
from app.config.external_services import ServiceTimeouts
from tests.fake_service import FakeService, refused, reply, timeout

TOIR_TIMEOUTS = ServiceTimeouts(timeout_s=10, retries=0, retry_delay_s=0)
TICKET = {
    "vehicle_id": "M333YK47",
    "session_id": "S-0005",
    "anomaly_type": "F08",
    "conclusion": "Нужна дефектовка",
    "urgency": "medium",
    "operations": ["Проверить ТНВД"],
    "spare_parts": [],
    "references": [{"manual": "236-3902150-Б РЭ", "pdf_page": 12}],
}


def send(service: FakeService, timeouts: ServiceTimeouts = TOIR_TIMEOUTS):
    async def run():
        async with service.client() as client:
            return await HttpToirAdapter(client, timeouts).create_ticket(TICKET)

    return asyncio.run(run())


def test_adapter_satisfies_the_interface():
    assert isinstance(HttpToirAdapter(FakeService().client(), TOIR_TIMEOUTS), ToirAdapter)


def test_201_gives_ticket_id():
    result = send(FakeService(reply(201, {"ticket_id": "TKT-0001", "status": "created"})))

    assert isinstance(result, Ok)
    assert result.value == "TKT-0001"
    assert [a.outcome for a in result.attempts] == ["201"]


def test_request_is_post_tickets_with_body_and_configured_timeout():
    service = FakeService(reply(201, {"ticket_id": "TKT-0001"}))

    send(service)

    request = service.requests[0]
    assert (request.method, request.url.path) == ("POST", "/tickets")
    assert json.loads(request.content) == TICKET
    assert request.extensions["timeout"]["read"] == 10


@pytest.mark.parametrize("step", [timeout(), refused(), reply(500), reply(503)])
def test_timeout_connection_failure_and_5xx_give_s43_unavailable(step):
    result = send(FakeService(step))

    assert isinstance(result, Failure)
    assert result.scenario is FailureScenario.TOIR_FAILED
    assert result.reason == "unavailable"


@pytest.mark.parametrize("step", [timeout(), refused(), reply(500)])
def test_unavailable_is_never_retried_even_if_retries_are_configured(step):
    service = FakeService(step)

    send(service, ServiceTimeouts(timeout_s=10, retries=2, retry_delay_s=1))

    assert len(service.requests) == 1


@pytest.mark.parametrize("status", [404, 422, 418, 400])
def test_rejections_give_s43_rejected_with_code_and_body(status):
    result = send(FakeService(reply(status, {"detail": "no"})))

    assert result.scenario is FailureScenario.TOIR_FAILED
    assert result.reason == "rejected"
    assert result.details["status_code"] == status
    assert json.loads(result.details["body"]) == {"detail": "no"}


def test_legacy_schema_gives_rejected_with_418():
    legacy = {"detail": "Я чайник", "legacy_fields": ["fault_id", "works"]}

    result = send(FakeService(reply(418, legacy)))

    assert (result.reason, result.details["status_code"]) == ("rejected", 418)
    assert "legacy_fields" in result.details["body"]


@pytest.mark.parametrize(
    "step", [reply(201, {"status": "created"}), reply(201, "ok"), reply(201, {"ticket_id": ""})]
)
def test_201_without_ticket_id_gives_rejected(step):
    result = send(FakeService(step))

    assert (result.scenario, result.reason) == (FailureScenario.TOIR_FAILED, "rejected")


def test_rejected_is_logged_as_error_with_code_body_and_ids(caplog):
    with caplog.at_level(logging.ERROR, logger="app.adapters.toir"):
        send(FakeService(reply(422, {"detail": "bad"})))

    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    message = record.getMessage()
    assert "422" in message
    assert "bad" in message
    assert "M333YK47" in message
    assert "S-0005" in message
    assert "Нужна дефектовка" not in message


def test_unavailable_is_not_logged_as_our_error(caplog):
    with caplog.at_level(logging.ERROR, logger="app.adapters.toir"):
        send(FakeService(timeout()))

    assert caplog.records == []


def test_toir_url_comes_from_settings_without_code_changes():
    from fastapi.testclient import TestClient

    from app.main import app, config

    with TestClient(app):
        client = app.state.adapters.toir._client
        assert str(client.base_url).rstrip("/") == str(config.settings.mock_toir_url).rstrip("/")
        assert app.state.adapters.toir._timeouts.retries == 0
