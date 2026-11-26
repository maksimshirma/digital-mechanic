import asyncio
import json

import pytest

from app.llm.client import LlmClient, LlmUnavailable
from app.llm.openrouter import OpenRouterClient
from app.llm.types import LlmError
from tests.fake_service import FakeService, refused, reply, timeout

BODY = {"choices": [{"message": {"role": "assistant", "content": "ок"}}]}
MESSAGES = [{"role": "user", "content": "привет"}]
UNAVAILABLE = "Ассистент недоступен, повторите."


def run(service: FakeService):
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def go():
        async with service.client() as http:
            transport = OpenRouterClient(http, "k", timeout_s=60)
            client = LlmClient(transport, "main/m", "other/fb", UNAVAILABLE, fake_sleep)
            return await client.complete(MESSAGES)

    return go, sleeps


def models(service: FakeService) -> list[str]:
    return [json.loads(r.content)["model"] for r in service.requests]


@pytest.mark.parametrize("failure", [reply(429), reply(503), timeout(), refused()])
def test_transient_failure_retries_with_growing_pauses(failure):
    service = FakeService(failure, failure, failure, reply(200, BODY))
    go, sleeps = run(service)

    result = asyncio.run(go())

    assert result.message["content"] == "ок"
    assert sleeps == [1, 2, 4]
    assert models(service) == ["main/m"] * 4


def test_success_on_first_try_has_no_pauses():
    service = FakeService(reply(200, BODY))
    go, sleeps = run(service)

    asyncio.run(go())

    assert sleeps == []
    assert len(service.requests) == 1


@pytest.mark.parametrize("status", [400, 401, 404, 422])
def test_other_4xx_are_not_retried_and_skip_fallback(status):
    service = FakeService(reply(status))
    go, sleeps = run(service)

    with pytest.raises(LlmError) as error:
        asyncio.run(go())

    assert error.value.status == status
    assert sleeps == []
    assert models(service) == ["main/m"]


def test_after_retries_request_goes_to_fallback_model():
    service = FakeService(reply(500), reply(500), reply(500), reply(500), reply(200, BODY))
    go, sleeps = run(service)

    result = asyncio.run(go())

    assert result.message["content"] == "ок"
    assert models(service) == ["main/m"] * 4 + ["other/fb"]
    assert sleeps == [1, 2, 4]


def test_both_models_down_gives_unavailable_message():
    service = FakeService(reply(503))
    go, sleeps = run(service)

    with pytest.raises(LlmUnavailable) as error:
        asyncio.run(go())

    assert error.value.message == UNAVAILABLE
    assert models(service) == ["main/m"] * 4 + ["other/fb"] * 4
    assert sleeps == [1, 2, 4, 1, 2, 4]


def test_fallback_model_4xx_is_raised_as_is():
    service = FakeService(*[reply(500)] * 4, reply(400))
    go, _ = run(service)

    with pytest.raises(LlmError) as error:
        asyncio.run(go())

    assert error.value.status == 400


def test_unavailable_text_exists_in_locale():
    from app.config.texts import load_texts

    texts, errors = load_texts()

    assert not errors
    assert texts["llm.unavailable"] == UNAVAILABLE
