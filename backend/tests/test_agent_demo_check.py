from datetime import UTC, datetime

from sqlalchemy import select

from app.adapters.demo import DemoModeDisabled
from app.db.history_import import RecordedCheck
from app.db.models import Check
from tests.agent_fixtures import ScriptedLlm, button_script
from tests.test_agent_stream import api, events  # noqa: F401


class FakeDemo:
    def __init__(self, on: bool = True) -> None:
        self.on = on

    def pick(self, vehicle_id: str, ml_session_id: str) -> RecordedCheck:
        if not self.on:
            raise DemoModeDisabled("демо-режим выключен")
        if ml_session_id != "S-0001":
            raise LookupError(f"у ТС {vehicle_id} нет проверки {ml_session_id}")
        return RecordedCheck(session_id="S-0001", checked_at=datetime.now(UTC), status="normal")


class RecordingMl:
    def __init__(self, inner) -> None:
        self.inner = inner
        self.asked: list[str] = []

    async def diagnose(self, vehicle_id: str, session_id: str):
        self.asked.append(session_id)
        return await self.inner.diagnose(vehicle_id, session_id)


def url(session_id: str) -> str:
    return f"/api/sessions/{session_id}/agent/stream"


def test_chosen_check_goes_to_ml_and_post_progress_stays(api):  # noqa: F811
    client, state, factory, session_id = api
    state.demo = FakeDemo()
    ml = RecordingMl(state.adapters.ml)
    state.adapters = type(state.adapters)(
        ml=ml,
        toir=state.adapters.toir,
        registry=state.adapters.registry,
        post=state.adapters.post,
        parts=state.adapters.parts,
    )
    state.llm = ScriptedLlm(*button_script())

    response = client.post(url(session_id), json={"kind": "button", "demo_check": "S-0001"})

    assert response.status_code == 200
    assert [kind for kind, _ in events(response)][-2:] == ["text", "done"]
    assert ml.asked == ["S-0001"]
    assert state.adapters.post.used == 0
    with factory() as db:
        assert db.scalar(select(Check)).ml_session_id == "S-0005"  # ответ FakeMl


def test_chosen_check_with_demo_off_is_409(api):  # noqa: F811
    client, state, _, session_id = api
    state.demo = FakeDemo(on=False)

    response = client.post(url(session_id), json={"kind": "button", "demo_check": "S-0001"})

    assert response.status_code == 409


def test_check_the_vehicle_does_not_have_is_422(api):  # noqa: F811
    client, state, _, session_id = api
    state.demo = FakeDemo()

    response = client.post(url(session_id), json={"kind": "button", "demo_check": "S-9999"})

    assert response.status_code == 422


def test_chosen_check_is_for_the_button_only(api):  # noqa: F811
    client, state, _, session_id = api
    state.demo = FakeDemo()

    body = {"kind": "chat", "text": "q", "demo_check": "S-0001"}

    assert client.post(url(session_id), json=body).status_code == 422
