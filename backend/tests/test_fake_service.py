import asyncio
import json

import httpx
import pytest

from tests.fake_service import FakeService, refused, reply, timeout


def call(service: FakeService, body: dict | None = None):
    async def run():
        async with service.client() as client:
            return await client.post("/diagnose", json=body or {})

    return asyncio.run(run())


def test_replies_without_a_port_and_records_the_request():
    service = FakeService(reply(200, {"status": "normal"}))
    response = call(service, {"vehicle_id": "A1"})
    assert response.status_code == 200
    assert response.json() == {"status": "normal"}
    assert json.loads(service.requests[0].content) == {"vehicle_id": "A1"}


def test_script_plays_in_order_and_repeats_the_last_step():
    service = FakeService(reply(500), reply(200, {"ok": True}))
    assert [call(service).status_code for _ in range(3)] == [500, 200, 200]
    assert len(service.requests) == 3


def test_timeout_is_raised_as_httpx_timeout():
    with pytest.raises(httpx.TimeoutException):
        call(FakeService(timeout()))


def test_refused_connection_is_raised_as_connect_error():
    with pytest.raises(httpx.ConnectError):
        call(FakeService(refused()))
