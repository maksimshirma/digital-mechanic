import asyncio
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import inspect

from app.adapters.demo import DemoMode, DemoModeDisabled, run_manual_diagnosis
from app.adapters.ml import HttpMlAdapter
from app.adapters.post import DbPostStation
from app.adapters.registry import JsonVehicleRegistry
from app.config.external_services import ServiceTimeouts
from app.db.bootstrap import prepare_database
from app.db.engine import make_engine
from app.db.history_import import load_vehicles
from app.db.migrate import alembic_config, upgrade_to_head
from tests.fake_service import FakeService, reply
from tests.test_history_import import entry, recorded, write_vehicles
from tests.test_ml_contract import ANOMALY

CAR = "M333YK47"
ML_TIMEOUTS = ServiceTimeouts(timeout_s=10, retries=0, retry_delay_s=0)


@pytest.fixture
def registry(tmp_path):
    path = write_vehicles(
        tmp_path / "vehicles.json",
        [
            entry(
                CAR,
                [
                    recorded("S-0003", "2026-10-30T10:00:00+03:00", status="check_failed"),
                    recorded("S-0001", "2026-10-01T10:00:00+03:00"),
                    recorded(
                        "S-0005",
                        "2026-11-19T14:50:00+03:00",
                        status="anomaly",
                        anomaly_type="F08",
                    ),
                ],
            )
        ],
    )
    return JsonVehicleRegistry(load_vehicles(path))


@pytest.fixture
def factory(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'demo.db'}", Decimal("1"))
    yield factory
    engine.dispose()


@pytest.fixture
def demo(factory, registry):
    return DemoMode(factory, True, registry)


def test_switch_is_off_by_default_and_options_are_refused(demo):
    assert demo.available is True
    assert demo.is_on() is False
    with pytest.raises(DemoModeDisabled):
        demo.options(CAR)
    with pytest.raises(DemoModeDisabled):
        demo.pick(CAR, "S-0001")


def test_switch_is_stored_in_the_database(demo, factory, registry):
    demo.set_on(True)

    assert DemoMode(factory, True, registry).is_on() is True
    demo.set_on(False)
    assert DemoMode(factory, True, registry).is_on() is False


def test_options_list_all_checks_by_time_with_labels(demo):
    demo.set_on(True)

    assert [(o.session_id, o.label) for o in demo.options(CAR)] == [
        ("S-0001", "S-0001 — норма"),
        ("S-0003", "S-0003 — сбой записи"),
        ("S-0005", "S-0005 — F08, отклонение"),
    ]


def test_env_off_hides_switch_and_refuses_even_if_database_says_on(factory, registry):
    DemoMode(factory, True, registry).set_on(True)
    locked = DemoMode(factory, False, registry)

    assert locked.available is False
    assert locked.is_on() is False
    with pytest.raises(DemoModeDisabled):
        locked.options(CAR)
    with pytest.raises(DemoModeDisabled):
        locked.pick(CAR, "S-0001")
    with pytest.raises(DemoModeDisabled):
        locked.set_on(True)


def test_pick_of_unknown_check_fails(demo):
    demo.set_on(True)

    with pytest.raises(LookupError, match="S-9999"):
        demo.pick(CAR, "S-9999")


def test_manual_pick_goes_to_ml_and_leaves_progress_alone(demo, factory, registry):
    demo.set_on(True)
    post = DbPostStation(factory, registry)
    service = FakeService(reply(200, {**ANOMALY, "vehicle_id": CAR, "session_id": "S-0001"}))

    async def run():
        async with service.client() as client:
            return await run_manual_diagnosis(
                demo, HttpMlAdapter(client, ML_TIMEOUTS), CAR, "S-0001"
            )

    manual = asyncio.run(run())

    assert manual.check.session_id == "S-0001"
    assert b'"session_id":"S-0001"' in service.requests[0].content
    assert post.has_checks(CAR) is True
    assert post.issue(CAR).session_id == "S-0005"


def test_manual_pick_does_not_unlock_exhausted_vehicle(demo, factory, registry):
    demo.set_on(True)
    post = DbPostStation(factory, registry)
    post.mark_used(CAR)

    demo.pick(CAR, "S-0005")

    assert post.has_checks(CAR) is False


def test_migration_creates_app_flags_and_matches_models(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    upgrade_to_head(url)

    engine = make_engine(url)
    assert "app_flags" in inspect(engine).get_table_names()
    engine.dispose()
    command.check(alembic_config(url))
