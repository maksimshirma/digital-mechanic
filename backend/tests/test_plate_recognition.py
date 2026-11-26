import asyncio

import pytest
from sqlalchemy import func, select

from app.agent.plate_recognition import recognize_plate
from app.config.texts import load_texts
from app.db.models import DiagnosticSession
from app.llm.client import LlmUnavailable
from app.llm.types import LlmError
from tests.agent_fixtures import ScriptedLlm, say
from tests.rules_fixtures import DIESEL_236
from tests.test_agent_photos import JPEG
from tests.test_agent_stream import api  # noqa: F401

TEXTS, _ = load_texts()
CARDS = [DIESEL_236]  # P456AT178


def recognize(answer: str):
    llm = ScriptedLlm(say(answer))
    return asyncio.run(recognize_plate(llm, TEXTS, JPEG, CARDS)), llm


def test_cyrillic_answer_is_converted_and_found_in_the_list():
    result, llm = recognize("Р456АТ178")

    assert result.status == "candidate"
    assert result.plate == "P456AT178" and result.card.vehicle_id == "P456AT178"
    messages, tools = llm.requests[0]
    assert tools is None
    assert messages[-1]["content"][1]["image_url"]["url"] == JPEG  # фото в запросе


def test_spaces_and_case_in_answer_do_not_matter():
    assert recognize("р 456 ат 178")[0].status == "candidate"


def test_unknown_plate_is_not_found():
    result, _ = recognize("А000АА00")

    assert result.status == "not_found" and result.plate == "A000AA00" and result.card is None


@pytest.mark.parametrize("answer", ["НЕТ", "нет", "", "Не могу прочитать номер на этом фото"])
def test_unreadable_answers_lead_to_choice_from_list(answer):
    assert recognize(answer)[0].status == "unread"


def post(client, session_id=None, **body):
    return client.post("/api/plate/recognize", json={"image": JPEG, **body})


def test_endpoint_returns_candidate_without_creating_a_session(api):  # noqa: F811
    client, state, factory, _ = api
    state.llm = ScriptedLlm(say("Р456АТ178"))
    with factory() as db:
        before = db.scalar(select(func.count()).select_from(DiagnosticSession))

    response = post(client)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "candidate" and data["vehicle"]["vehicle_id"] == "P456AT178"
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(DiagnosticSession)) == before


@pytest.mark.parametrize(("answer", "reason"), [("А000АА00", "not_found"), ("НЕТ", "unread")])
def test_endpoint_offers_list_when_not_found_or_unread(api, answer, reason):  # noqa: F811
    client, state, _, _ = api
    state.llm = ScriptedLlm(say(answer))

    data = post(client).json()

    assert data["status"] == "choose_from_list" and data["reason"] == reason
    assert [v["vehicle_id"] for v in data["vehicles"]] == ["P456AT178"]


def test_endpoint_rejects_bad_image_and_reports_llm_outage(api):  # noqa: F811
    client, state, _, _ = api
    state.llm = ScriptedLlm(say("x"))

    assert post(client, image="data:image/gif;base64,AAAA").status_code == 422
    assert state.llm.requests == []

    class Down:
        async def complete(self, messages, tools):
            raise LlmUnavailable(TEXTS["llm.unavailable"], LlmError("503"))

    state.llm = Down()
    response = post(client)
    assert response.status_code == 503
    assert response.json()["detail"] == "Ассистент недоступен, повторите."
