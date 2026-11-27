from dataclasses import dataclass
from decimal import Decimal

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.adapters.assembly import build_adapters
from app.adapters.demo import DemoMode
from app.adapters.post import DbPostStation
from app.adapters.registry import JsonVehicleRegistry
from app.db.bootstrap import prepare_database
from app.db.history_import import import_history, load_vehicles
from app.mechanic.api import router
from tests.agent_fixtures import FakeMl
from tests.test_history_import import entry, recorded, write_vehicles

CAR = "M333YK47"
OTHER = "A001AA77"


@dataclass
class MechanicEnv:
    client: TestClient
    app: FastAPI
    factory: object
    post: DbPostStation
    demo: DemoMode


def vehicles_file(tmp_path):
    return write_vehicles(
        tmp_path / "vehicles.json",
        [
            entry(
                CAR,
                [
                    recorded("S-0001", "2026-10-01T10:00:00+03:00"),
                    recorded("S-0003", "2026-10-30T10:00:00+03:00", status="check_failed"),
                    recorded(
                        "S-0005",
                        "2026-11-19T14:50:00+03:00",
                        status="anomaly",
                        anomaly_type="F08",
                    ),
                ],
            ),
            entry(OTHER, [], garage_no="Г-202", make="КАМАЗ", model="КАМАЗ-5490"),
        ],
    )


@pytest.fixture
def mechanic(tmp_path):
    vehicles = load_vehicles(vehicles_file(tmp_path))
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'mechanic.db'}", Decimal("1"))
    import_history(factory, vehicles)
    registry = JsonVehicleRegistry(vehicles)
    post = DbPostStation(factory, registry)
    app = FastAPI()
    holder = APIRouter(prefix="/api")
    holder.include_router(router)
    app.include_router(holder)
    app.state.session_factory = factory
    app.state.adapters = build_adapters(ml=FakeMl(None), toir=None, registry=registry, post=post)
    app.state.demo = DemoMode(factory, True, registry)
    yield MechanicEnv(TestClient(app), app, factory, post, app.state.demo)
    engine.dispose()
