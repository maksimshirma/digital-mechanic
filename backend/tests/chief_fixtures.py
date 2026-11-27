from dataclasses import dataclass
from decimal import Decimal

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.access.guard import require_access
from app.access.tokens import Role
from app.adapters.assembly import build_adapters
from app.adapters.post import DbPostStation
from app.adapters.registry import JsonVehicleRegistry
from app.chief.api import router
from app.db.bootstrap import prepare_database
from app.db.history_import import import_history, load_vehicles
from app.rules.backfill import fill_scenarios
from app.rules.engine import ScenarioEngine
from tests.agent_fixtures import FakeMl
from tests.rules_fixtures import repository_rules
from tests.test_history_import import entry, write_vehicles
from tests.test_history_import import recorded as base_recorded

CALM = "A001AA77"  # норма, 6 проверок: в ряд score входят последние 5 валидных
QUARANTINE = "B002BB77"  # последняя проверка S10
EMPTY = "C003CC77"  # проверок нет
FAILED = "D004DD77"  # одна check_failed


def recorded(session_id: str, checked_at: str, status: str = "normal", **extra) -> dict:
    return base_recorded(session_id, checked_at, status, signal_quality="good", **extra)


def last_played(session_id: str, vehicle_id: str) -> dict:
    """Последняя записанная проверка ТС: её играет заглушка поста, в историю не входит."""
    return recorded(session_id, "2026-12-01T10:00:00+03:00", vehicle_id=vehicle_id)


def vehicles_file(tmp_path):
    calm = [
        recorded(
            f"S-{n:04d}",
            f"2026-10-{n:02d}T10:00:00+03:00",
            confidence=0.8,
            anomaly_score=round(0.1 * n, 2),
            vehicle_id=CALM,
        )
        for n in range(1, 7)
    ]
    calm.append(recorded("S-0099", "2026-10-20T10:00:00+03:00", "check_failed", vehicle_id=CALM))
    calm.append(last_played("S-0900", CALM))
    return write_vehicles(
        tmp_path / "vehicles.json",
        [
            entry(CALM, calm),
            entry(
                QUARANTINE,
                [
                    recorded(
                        "S-0101",
                        "2026-11-01T10:00:00+03:00",
                        "anomaly",
                        anomaly_type="F09",
                        confidence=0.9,
                        anomaly_score=0.9,
                        vehicle_id=QUARANTINE,
                    ),
                    last_played("S-0901", QUARANTINE),
                ],
                garage_no="Г-202",
            ),
            entry(EMPTY, [], garage_no="Г-303"),
            entry(
                FAILED,
                [
                    recorded(
                        "S-0201", "2026-11-02T10:00:00+03:00", "check_failed", vehicle_id=FAILED
                    ),
                    last_played("S-0902", FAILED),
                ],
                garage_no="Г-404",
            ),
        ],
    )


@dataclass
class ChiefEnv:
    client: TestClient
    app: FastAPI
    factory: object
    role: list


@pytest.fixture
def chief(tmp_path):
    vehicles = load_vehicles(vehicles_file(tmp_path))
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'chief.db'}", Decimal("1"))
    import_history(factory, vehicles)
    rules, groups = repository_rules()
    fill_scenarios(factory, ScenarioEngine(rules, groups), JsonVehicleRegistry(vehicles).vehicles())
    registry = JsonVehicleRegistry(vehicles)
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(router)
    app.include_router(holder)
    app.state.session_factory = factory
    app.state.fleet_groups = groups
    app.state.adapters = build_adapters(
        ml=FakeMl(None), toir=None, registry=registry, post=DbPostStation(factory, registry)
    )
    role = [Role.CHIEF]
    app.dependency_overrides[require_access] = lambda: role[0]
    yield ChiefEnv(TestClient(app), app, factory, role)
    engine.dispose()
