from fastapi.testclient import TestClient

from app.adapters.demo import DemoMode
from tests.mechanic_fixtures import CAR, mechanic  # noqa: F401


def checks_left(env) -> bool:
    by_id = {v["vehicle_id"]: v for v in env.client.get("/api/vehicles").json()}
    return by_id[CAR]["checks_left"]


def test_demo_state_and_switch(mechanic):  # noqa: F811
    client = mechanic.client
    assert client.get("/api/demo").json() == {"available": True, "on": False}

    assert client.put("/api/demo", json={"on": True}).json() == {"available": True, "on": True}
    assert client.get("/api/demo").json()["on"] is True


def test_switch_is_refused_when_demo_mode_is_unavailable(mechanic):  # noqa: F811
    app = mechanic.app
    app.state.demo = DemoMode(mechanic.factory, False, app.state.adapters.registry)
    client = TestClient(app)

    assert client.get("/api/demo").json() == {"available": False, "on": False}
    assert client.put("/api/demo", json={"on": True}).status_code == 409


def test_demo_checks_list_every_recorded_check(mechanic):  # noqa: F811
    client = mechanic.client
    assert client.get(f"/api/vehicles/{CAR}/demo-checks").status_code == 409
    client.put("/api/demo", json={"on": True})

    body = client.get(f"/api/vehicles/{CAR}/demo-checks").json()

    assert body == [
        {"session_id": "S-0001", "label": "S-0001 — норма"},
        {"session_id": "S-0003", "label": "S-0003 — сбой записи"},
        {"session_id": "S-0005", "label": "S-0005 — F08, отклонение"},
    ]
    assert client.get("/api/vehicles/X000XX00/demo-checks").status_code == 404


def test_reset_progress_returns_the_recorded_check(mechanic):  # noqa: F811
    client = mechanic.client
    client.put("/api/demo", json={"on": True})
    mechanic.post.mark_used(CAR)
    assert checks_left(mechanic) is False

    assert client.post(f"/api/vehicles/{CAR}/reset-progress").status_code == 204
    assert checks_left(mechanic) is True


def test_reset_progress_needs_demo_mode(mechanic):  # noqa: F811
    assert mechanic.client.post(f"/api/vehicles/{CAR}/reset-progress").status_code == 409
    assert mechanic.client.post("/api/vehicles/X000XX00/reset-progress").status_code == 404
