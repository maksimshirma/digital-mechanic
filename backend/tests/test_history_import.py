import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config.errors import ConfigError
from app.db.bootstrap import DEFAULT_SUBSCRIBER_ID, prepare_database
from app.db.history_import import import_history, load_vehicles
from app.db.models import Check, DiagnosticSession, Draft, JournalStep, SessionSource, Ticket

BACKEND_DIR = Path(__file__).resolve().parents[1]


def recorded(session_id: str, checked_at: str, status: str = "normal", **extra) -> dict:
    return {
        "session_id": session_id,
        "checked_at": checked_at,
        "vehicle_id": "M333YK47",
        "status": status,
        "anomaly_type": None,
        "anomaly_score": 0.1,
        "model_version": "mock-v1",
        **extra,
    }


def entry(vehicle_id: str, sessions: list[dict] | None = None, **extra) -> dict:
    return {
        "vehicle_id": vehicle_id,
        "garage_no": "Г-101",
        "make": "МАЗ",
        "model": "МАЗ-5337",
        "vehicle_type": "грузовой автомобиль",
        "engine_model": "ЯМЗ-236М2",
        "fuel": "дизель",
        "sessions": sessions or [],
        **extra,
    }


def write_vehicles(path: Path, vehicles: list[dict]) -> Path:
    path.write_text(json.dumps({"vehicles": vehicles}, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'import.db'}", Decimal("1"))
    yield factory
    engine.dispose()


@pytest.fixture
def vehicles(tmp_path):
    path = write_vehicles(
        tmp_path / "vehicles.json",
        [
            entry(
                "M333YK47",
                [
                    # Намеренно не по порядку: последняя определяется по checked_at
                    recorded("S-0006", "2026-11-19T14:50:00+03:00"),
                    recorded("S-0004", "2026-10-08T07:20:00+03:00"),
                    recorded(
                        "S-0005",
                        "2026-10-29T15:20:00+03:00",
                        status="anomaly",
                        anomaly_type="F08",
                    ),
                ],
            ),
            entry("P456AT178", [recorded("S-0001", "2026-10-17T17:20:00+03:00")]),
        ],
    )
    return load_vehicles(path)


def count(factory, model) -> int:
    with factory() as session:
        return session.scalar(select(func.count()).select_from(model))


def test_all_checks_except_last_per_vehicle_are_imported(factory, vehicles):
    created = import_history(factory, vehicles)

    assert created == 2
    with factory() as session:
        ids = [c.ml_session_id for c in session.scalars(select(Check).order_by(Check.id))]
    assert ids == ["S-0004", "S-0005"]


def test_imported_session_is_completed_import_of_default_subscriber(factory, vehicles):
    import_history(factory, vehicles)

    with factory() as session:
        for imported in session.scalars(select(DiagnosticSession)):
            assert imported.status.value == "completed"
            assert imported.source is SessionSource.IMPORT
            assert imported.subscriber_id == DEFAULT_SUBSCRIBER_ID
            assert imported.vehicle_id == "M333YK47"
    assert count(factory, Draft) == count(factory, Ticket) == count(factory, JournalStep) == 0


def test_time_is_checked_at_in_utc(factory, vehicles):
    import_history(factory, vehicles)

    with factory() as session:
        first = session.scalars(select(Check).order_by(Check.id)).first()
        imported = session.get(DiagnosticSession, first.session_id)
    assert first.checked_at == datetime(2026, 10, 8, 4, 20, tzinfo=UTC)
    assert imported.created_at == first.checked_at


def test_ml_response_is_kept_whole_without_checked_at(factory, vehicles):
    import_history(factory, vehicles)

    with factory() as session:
        second = session.scalars(select(Check).order_by(Check.id)).all()[1]
    assert second.ml_response["anomaly_type"] == "F08"
    assert second.ml_response["status"] == "anomaly"
    assert second.ml_response["model_version"] == "mock-v1"
    assert "checked_at" not in second.ml_response


def test_repeated_import_creates_no_duplicates(factory, vehicles):
    import_history(factory, vehicles)

    assert import_history(factory, vehicles) == 0
    assert count(factory, DiagnosticSession) == 2


def test_scenario_comes_from_function_with_history_before_check(factory, vehicles):
    calls: list[tuple[str, list[str]]] = []

    def fake_scenario(check: dict, history: list[dict]) -> str:
        calls.append((check["session_id"], [past["session_id"] for past in history]))
        return f"X{len(history)}"

    import_history(factory, vehicles, fake_scenario)

    assert calls == [("S-0004", []), ("S-0005", ["S-0004"])]
    with factory() as session:
        scenarios = [c.scenario for c in session.scalars(select(Check).order_by(Check.id))]
    assert scenarios == ["X0", "X1"]


def test_missing_field_is_reported_with_file_and_field(tmp_path):
    path = write_vehicles(
        tmp_path / "vehicles.json",
        [
            entry(
                "A",
                [{"session_id": "S-1", "checked_at": "2026-10-08T07:20:00+03:00"}],
            )
        ],
    )

    with pytest.raises(ConfigError) as error:
        load_vehicles(path)

    assert error.value.lines == ["vehicles.json: vehicles.0.sessions.0.status — не задано"]


def test_time_without_timezone_is_rejected(tmp_path):
    path = write_vehicles(
        tmp_path / "vehicles.json",
        [entry("A", [recorded("S-1", "2026-10-08T07:20:00")])],
    )

    with pytest.raises(ConfigError) as error:
        load_vehicles(path)

    assert error.value.lines[0].startswith("vehicles.json: vehicles.0.sessions.0.checked_at")


def test_broken_json_is_reported(tmp_path):
    path = tmp_path / "vehicles.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(ConfigError) as error:
        load_vehicles(path)

    assert error.value.lines[0].startswith("vehicles.json: не удалось прочитать")


def test_startup_exits_with_message_on_broken_vehicles_file(tmp_path):
    path = write_vehicles(tmp_path / "vehicles.json", [{"vehicle_id": "A"}])
    env = {**os.environ, "VEHICLES_PATH": str(path)}

    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 1
    assert "vehicles.json: vehicles.0.sessions — не задано" in result.stderr
    assert "Traceback" not in result.stderr
