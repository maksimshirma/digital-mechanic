import asyncio

import pytest

from app.llm.openrouter import OpenRouterClient, with_cache_control
from app.llm.types import LlmError
from tests.fake_service import FakeService, refused, reply, timeout

OK_BODY = {
    "model": "anthropic/claude-haiku-4.5",
    "choices": [{"message": {"role": "assistant", "content": "Готово"}}],
    "usage": {
        "prompt_tokens": 5000,
        "completion_tokens": 20,
        "cost": 0.0012,
        "prompt_tokens_details": {"cached_tokens": 4096, "cache_write_tokens": 0},
    },
}
MESSAGES = [
    {"role": "system", "content": "Ты механик-помощник"},
    {"role": "user", "content": "Привет"},
]


def complete(service: FakeService, *, key: str = "k", model: str = "m/one", **kwargs):
    async def run():
        async with service.client() as http:
            return await OpenRouterClient(http, key, timeout_s=60).complete(
                model, MESSAGES, **kwargs
            )

    return asyncio.run(run())


def test_request_goes_to_given_model_with_key():
    service = FakeService(reply(200, OK_BODY))

    complete(service, model="m/one")

    import json

    request = service.requests[0]
    assert request.url.path == "/chat/completions"
    assert request.headers["authorization"] == "Bearer k"
    assert json.loads(request.content)["model"] == "m/one"


def test_reply_carries_message_and_usage_with_cache_share():
    reply_ = complete(FakeService(reply(200, OK_BODY)))

    assert reply_.message["content"] == "Готово"
    assert reply_.usage.prompt_tokens == 5000
    assert reply_.usage.cached_tokens == 4096
    assert reply_.usage.cost_usd == 0.0012
    assert reply_.usage.cached_share == pytest.approx(4096 / 5000)


def test_usage_without_details_has_no_cache():
    body = {**OK_BODY, "usage": {"prompt_tokens": 10, "completion_tokens": 1}}

    assert complete(FakeService(reply(200, body))).usage.cached_share == 0


def test_cache_control_marks_last_system_block_only():
    marked = with_cache_control(MESSAGES + [{"role": "user", "content": "ещё"}])

    assert marked[0]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert marked[1] == MESSAGES[1]
    assert MESSAGES[0]["content"] == "Ты механик-помощник"  # исходные не меняются


def test_request_carries_cache_control_and_can_skip_it():
    import json

    service = FakeService(reply(200, OK_BODY))
    complete(service)
    sent = json.loads(service.requests[0].content)["messages"][0]["content"]
    assert sent[-1]["cache_control"] == {"type": "ephemeral"}

    service = FakeService(reply(200, OK_BODY))
    complete(service, cache_prefix=False)
    assert (
        json.loads(service.requests[0].content)["messages"][0]["content"] == MESSAGES[0]["content"]
    )


@pytest.mark.parametrize(
    ("step", "retryable"),
    [
        (reply(429), True),
        (reply(503), True),
        (timeout(), True),
        (refused(), True),
        (reply(400), False),
        (reply(401), False),
    ],
)
def test_failures_are_classified(step, retryable):
    with pytest.raises(LlmError) as error:
        complete(FakeService(step))

    assert error.value.retryable is retryable


def test_missing_key_fails_without_request():
    service = FakeService(reply(200, OK_BODY))

    with pytest.raises(LlmError, match="OPENROUTER_API_KEY"):
        complete(service, key="")

    assert service.requests == []


def test_malformed_ok_response_is_not_retryable():
    with pytest.raises(LlmError) as error:
        complete(FakeService(reply(200, {"nope": 1})))

    assert error.value.retryable is False
