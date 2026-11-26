from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.bootstrap import prepare_database
from app.db.checks import is_valid, stored_result
from app.db.history_import import VehicleEntry, import_history
from app.db.models import Check
from app.rules.backfill import fill_scenarios
from app.rules.engine import ScenarioEngine
from tests.rules_fixtures import (
    S0001,
    S0061,
    S0062,
    S0063,
    S0079,
    S0187,
    edited_rules,
    repository_rules,
)

DIESEL_536 = {
    "garage_no": "Г-1",
    "make": "МАЗ",
    "model": None,
    "vehicle_type": "грузовой автомобиль",
    "engine_model": "ЯМЗ-536",
    "fuel": "дизель",
}


def vehicle(vehicle_id: str, *responses: dict) -> VehicleEntry:
    """ТС с записанными проверками раз в день; последняя в историю не импортируется."""
    sessions = [
        {**response, "vehicle_id": vehicle_id, "checked_at": f"2026-10-{day:02d}T10:00:00+03:00"}
        for day, response in enumerate(responses, start=1)
    ]
    return VehicleEntry(vehicle_id=vehicle_id, sessions=sessions, **DIESEL_536)


VEHICLES = [
    # S-0061 (F01) → сбой → S-0063 (повтор F01 с warning) → норма → последняя не импортируется
    vehicle("O658MX98", S0061, S0062, S0063, S0187, S0001),
    # S-0079: F13 у дизеля — S19
    vehicle("M260EH47", S0001, S0079, S0001),
]


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'fill.db'}", Decimal("1"))
    yield factory
    engine.dispose()


def scenarios(factory) -> dict[str, str | None]:
    with factory() as db:
        return {c.ml_session_id: c.scenario for c in db.scalars(select(Check).order_by(Check.id))}


def test_backfill_gives_every_imported_check_a_scenario(factory):
    import_history(factory, VEHICLES)

    filled = fill_scenarios(factory, ScenarioEngine(*repository_rules()), VEHICLES)

    assert filled == 6
    assert scenarios(factory) == {
        "S-0061": "S11",
        "S-0062": "S30",
        "S-0063": "S14",
        # Норма после дефекта S-0061 в окне — S02: видит уже посчитанные прошлые
        "S-0187": "S02",
        "S-0001": "S00",
        "S-0079": "S19",
    }
    with factory() as db:
        checks = list(db.scalars(select(Check)))
    assert all(stored_result(c) is not None for c in checks)
    [s19] = [c for c in checks if c.ml_session_id == "S-0079"]
    assert not is_valid(s19)
    assert stored_result(s19).notify_chief is True


def test_repeated_backfill_keeps_computed_scenarios_after_threshold_change(factory, tmp_path):
    import_history(factory, VEHICLES)
    fill_scenarios(factory, ScenarioEngine(*repository_rules()), VEHICLES)
    before = scenarios(factory)

    # С порогом confidence 0.75 S-0061 (0.71) стал бы S13
    changed = edited_rules(tmp_path, "scenarios.yaml", "high: 0.70", "high: 0.75")
    filled = fill_scenarios(factory, ScenarioEngine(*changed), VEHICLES)

    assert filled == 0
    assert scenarios(factory) == before


def test_backfill_error_rolls_back_everything(factory):
    import_history(factory, VEHICLES)

    class Broken(ScenarioEngine):
        def decide(self, outcome, card, history, search=None):
            if outcome["session_id"] == "S-0079":
                raise RuntimeError("сбой движка")
            return super().decide(outcome, card, history, search)

    with pytest.raises(RuntimeError):
        fill_scenarios(factory, Broken(*repository_rules()), VEHICLES)

    assert set(scenarios(factory).values()) == {None}


def test_app_startup_imports_then_fills_scenarios(tmp_path, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main.config.settings, "database_url", f"sqlite:///{tmp_path / 'app.db'}")
    monkeypatch.setattr(main, "vehicles", VEHICLES)

    with TestClient(main.app):
        assert None not in scenarios(main.app.state.session_factory).values()
