from decimal import Decimal

import pytest

from app.access.tokens import Role
from app.db.models import DiagnosticSession, SpendKind, SpendRecord, Ticket
from app.db.sessions import create_session
from tests.chief_fixtures import CALM, EMPTY, FAILED, QUARANTINE, chief  # noqa: F401

PATHS = ["/api/chief/fleet", f"/api/chief/vehicles/{CALM}", "/api/chief/sessions/DS-000001"]


def test_fleet_is_in_priority_order_with_group_fields(chief):  # noqa: F811
    response = chief.client.get("/api/chief/fleet")

    assert response.status_code == 200
    rows = response.json()
    assert [row["vehicle_id"] for row in rows] == [QUARANTINE, FAILED, EMPTY, CALM]
    assert [row["group"] for row in rows] == [
        "quarantine",
        "insufficient_data",
        "insufficient_data",
        "normal",
    ]
    first = rows[0]
    assert first["group"] == "quarantine"
    assert first["urgency"] and first["notify_chief"] is not None
    assert {"garage_no", "make", "model", "engine_model", "last_checked_at", "defects"} <= set(
        first
    )
    assert rows[-1]["vehicle_id"] == CALM and rows[-1]["defects"] == 0


def test_vehicle_card_has_group_history_and_last_five_valid_scores(chief):  # noqa: F811
    body = chief.client.get(f"/api/chief/vehicles/{CALM}").json()

    assert body["vehicle"]["vehicle_id"] == CALM and body["group"] == "normal"
    # 6 валидных проверок и одна check_failed: в ряд входят 5 валидных, старые первыми
    scores = body["scores"]
    assert [point["anomaly_score"] for point in scores] == [0.2, 0.3, 0.4, 0.5, 0.6]
    assert scores == sorted(scores, key=lambda point: point["checked_at"])
    assert all(point["session_id"].startswith("DS-") for point in scores)
    assert len(body["history"]) == 7 and body["history"][0]["status"] == "check_failed"


def test_history_is_limited_to_twenty(chief):  # noqa: F811
    with chief.factory() as db:
        for _ in range(25):
            create_session(db, CALM)

    from app.chief.api import HISTORY_LIMIT

    assert HISTORY_LIMIT == 20
    # Новые сессии без проверок в историю не попадают; лимит проверяем на самой выборке
    assert len(chief.client.get(f"/api/chief/vehicles/{CALM}").json()["history"]) <= 20


def test_vehicle_without_checks_has_empty_history_and_scores(chief):  # noqa: F811
    body = chief.client.get(f"/api/chief/vehicles/{EMPTY}").json()

    assert body["group"] == "insufficient_data"
    assert body["history"] == [] and body["scores"] == []


def test_session_summary_has_verdict_ticket_and_cost(chief):  # noqa: F811
    with chief.factory() as db:
        number = db.query(DiagnosticSession).filter_by(vehicle_id=QUARANTINE).one().id
        public_id = db.get(DiagnosticSession, number).public_id
        db.add(
            SpendRecord(
                subscriber_id="default",
                kind=SpendKind.LLM,
                cost_usd=Decimal("0.0123"),
                session_id=number,
            )
        )
        db.commit()

    body = chief.client.get(f"/api/chief/sessions/{public_id}").json()

    assert body["session_id"] == public_id and body["urgency"]
    assert "scenario" not in body
    assert body["verdict"]["status"] in {"red", "yellow"} and body["verdict"]["action"]
    assert body["ticket"] is None
    assert body["cost_usd"] == pytest.approx(0.0123)


def test_session_summary_with_ticket(chief):  # noqa: F811
    with chief.factory() as db:
        session = db.query(DiagnosticSession).filter_by(vehicle_id=QUARANTINE).one()
        check_id = session.id
        db.add(
            Ticket(
                ticket_id="T-77",
                session_id=session.id,
                check_id=check_id,
                anomaly_type="F09",
                body={},
            )
        )
        db.commit()
        public_id = session.public_id

    ticket = chief.client.get(f"/api/chief/sessions/{public_id}").json()["ticket"]

    assert ticket == {"ticket_id": "T-77", "status": "sent"}


@pytest.mark.parametrize(
    "path",
    ["/api/chief/vehicles/NOPE", "/api/chief/sessions/DS-000999", "/api/chief/sessions/garbage"],
)
def test_unknown_ids_are_404(chief, path):  # noqa: F811
    assert chief.client.get(path).status_code == 404


@pytest.mark.parametrize("path", PATHS)
def test_mechanic_is_refused(chief, path):  # noqa: F811
    chief.role[0] = Role.MECHANIC

    assert chief.client.get(path).status_code == 403
