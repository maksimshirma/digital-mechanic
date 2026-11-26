import asyncio
import base64
import json

import pytest

from app.agent.images import MAX_IMAGE_BYTES, InvalidImage, validate_images
from app.llm.openrouter import OpenRouterClient
from tests.agent_fixtures import ScriptedLlm, say
from tests.fake_service import FakeService, reply
from tests.test_agent_stream import api, events  # noqa: F401

JPEG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0fake").decode()
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNGfake").decode()
BODY = {"choices": [{"message": {"role": "assistant", "content": "ок"}}]}


@pytest.mark.parametrize("url", [JPEG, PNG])
def test_jpeg_and_png_are_accepted(url):
    assert validate_images([url]) == [url]


@pytest.mark.parametrize(
    "url",
    [
        "data:image/gif;base64,AAAA",
        "data:image/webp;base64,AAAA",
        "https://example.com/a.jpg",
        "data:image/jpeg;base64,",
        "не фото",
    ],
)
def test_other_formats_and_non_data_urls_are_rejected(url):
    with pytest.raises(InvalidImage):
        validate_images([url])


def test_size_and_count_limits():
    big = "data:image/jpeg;base64," + base64.b64encode(b"0" * (MAX_IMAGE_BYTES + 1)).decode()

    with pytest.raises(InvalidImage, match="больше"):
        validate_images([big])
    with pytest.raises(InvalidImage, match="не больше"):
        validate_images([JPEG] * 4)


def test_llm_client_sends_text_and_image_in_one_request():
    service = FakeService(reply(200, BODY))
    messages = [
        {"role": "system", "content": "s"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Что это?"},
                {"type": "image_url", "image_url": {"url": JPEG}},
            ],
        },
    ]

    async def run():
        async with service.client() as http:
            return await OpenRouterClient(http, "k", 60).complete("m/one", messages)

    asyncio.run(run())

    assert len(service.requests) == 1
    sent = json.loads(service.requests[0].content)["messages"][1]["content"]
    assert sent[0] == {"type": "text", "text": "Что это?"}
    assert sent[1]["image_url"]["url"] == JPEG


def test_chat_photo_reaches_the_model_with_the_question(api):  # noqa: F811
    client, state, _, session_id = api
    state.llm = ScriptedLlm(say("Вижу форсунку"))
    body = {"kind": "chat", "text": "Что это?", "images": [JPEG]}

    response = client.post(f"/api/sessions/{session_id}/agent/stream", json=body)

    assert [kind for kind, _ in events(response)] == ["status", "text", "done"]
    content = state.llm.requests[0][0][-1]["content"]
    assert content[0] == {"type": "text", "text": "Что это?"}
    assert content[1]["image_url"]["url"] == JPEG


def test_bad_photo_in_chat_is_rejected_before_the_model(api):  # noqa: F811
    client, state, _, session_id = api
    state.llm = ScriptedLlm(say("не должен вызываться"))
    body = {"kind": "chat", "text": "q", "images": ["data:image/gif;base64,AAAA"]}

    response = client.post(f"/api/sessions/{session_id}/agent/stream", json=body)

    assert response.status_code == 422
    assert state.llm.requests == []


def test_button_takes_no_photos(api):  # noqa: F811
    client, _, _, session_id = api

    response = client.post(
        f"/api/sessions/{session_id}/agent/stream", json={"kind": "button", "images": [JPEG]}
    )

    assert response.status_code == 422
