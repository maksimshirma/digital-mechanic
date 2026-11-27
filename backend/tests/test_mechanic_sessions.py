from app.db.checks import add_check
from app.db.models import DiagnosticSession, EndReason, SessionStatus
from app.db.search import parse_session_id
from app.db.sessions import create_session
from tests.mechanic_fixtures import CAR, OTHER, mechanic  # noqa: F401
from tests.rules_fixtures import stored as stored_result


def stored(env, public_id: str) -> DiagnosticSession:
    with env.factory() as db:
        return db.get(DiagnosticSession, parse_session_id(public_id))


def test_vehicles_list_cards_with_checks_left(mechanic):  # noqa: F811
    body = mechanic.client.get("/api/vehicles").json()

    by_id = {vehicle["vehicle_id"]: vehicle for vehicle in body}
    assert by_id[CAR] == {
        "vehicle_id": CAR,
        "garage_no": "Г-101",
        "make": "МАЗ",
        "model": "МАЗ-5337",
        "engine_model": "ЯМЗ-236М2",
        "checks_left": True,
    }
    assert by_id[OTHER]["checks_left"] is False


def test_checks_left_turns_false_after_the_last_check_is_used(mechanic):  # noqa: F811
    mechanic.post.mark_used(CAR)

    by_id = {v["vehicle_id"]: v for v in mechanic.client.get("/api/vehicles").json()}

    assert by_id[CAR]["checks_left"] is False


def test_session_is_created_for_a_confirmed_vehicle(mechanic):  # noqa: F811
    response = mechanic.client.post("/api/sessions", json={"vehicle_id": CAR})

    assert response.status_code == 201
    body = response.json()
    assert body["session_id"].startswith("DS-")
    assert body["vehicle"]["vehicle_id"] == CAR and body["vehicle"]["checks_left"] is True
    assert stored(mechanic, body["session_id"]).status is SessionStatus.ACTIVE


def test_new_session_supersedes_the_active_one(mechanic):  # noqa: F811
    first = mechanic.client.post("/api/sessions", json={"vehicle_id": CAR}).json()["session_id"]
    second = mechanic.client.post("/api/sessions", json={"vehicle_id": CAR}).json()["session_id"]

    old = stored(mechanic, first)
    assert old.status is SessionStatus.COMPLETED and old.end_reason is EndReason.SUPERSEDED
    assert stored(mechanic, second).status is SessionStatus.ACTIVE


def test_unknown_vehicle_is_404(mechanic):  # noqa: F811
    client = mechanic.client
    assert client.post("/api/sessions", json={"vehicle_id": "X000XX00"}).status_code == 404
    assert client.get("/api/vehicles/X000XX00/history").status_code == 404


def test_history_lists_latest_entries_newest_first(mechanic):  # noqa: F811
    body = mechanic.client.get(f"/api/vehicles/{CAR}/history").json()

    # Импортируются все проверки, кроме последней: её проигрывает заглушка поста
    assert [entry["status"] for entry in body] == ["check_failed", "normal"]
    first = body[0]
    assert first["kind"] == "check" and first["session_id"].startswith("DS-")
    assert set(first) == {"kind", "at", "session_id", "scenario", "status", "ticket_id"}
    assert first["ticket_id"] is None


def test_history_limit_defaults_to_five(mechanic):  # noqa: F811
    with mechanic.factory() as db:
        session = create_session(db, CAR)
        for number in range(6):
            body = {"vehicle_id": CAR, "session_id": f"S-01{number:02}", "status": "normal"}
            add_check(db, session, body, stored_result("S02"))

    client = mechanic.client
    assert len(client.get(f"/api/vehicles/{CAR}/history").json()) == 5
    assert len(client.get(f"/api/vehicles/{CAR}/history?limit=1").json()) == 1


def test_complete_closes_the_session_manually(mechanic):  # noqa: F811
    sid = mechanic.client.post("/api/sessions", json={"vehicle_id": CAR}).json()["session_id"]

    assert mechanic.client.post(f"/api/sessions/{sid}/complete").status_code == 204
    session = stored(mechanic, sid)
    assert session.status is SessionStatus.COMPLETED and session.end_reason is EndReason.MANUAL
    assert mechanic.client.post(f"/api/sessions/{sid}/complete").status_code == 409


def test_complete_unknown_session_is_404(mechanic):  # noqa: F811
    assert mechanic.client.post("/api/sessions/DS-999999/complete").status_code == 404
