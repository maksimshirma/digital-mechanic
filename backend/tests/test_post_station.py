import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.adapters.ml import HttpMlAdapter
from app.adapters.ports import PostStation
from app.adapters.post import DbPostStation, run_diagnosis
from app.adapters.registry import JsonVehicleRegistry
from app.adapters.result import Failure, FailureScenario, Ok
from app.config.external_services import ServiceTimeouts
from app.db.bootstrap import prepare_database
from app.db.history_import import import_history, load_vehicles
from app.db.models import Check, DiagnosticSession
from tests.fake_service import FakeService, refused, reply, timeout
from tests.test_history_import import entry, recorded, write_vehicles
from tests.test_ml_contract import ANOMALY, CHECK_FAILED

CAR = "M333YK47"
ML_TIMEOUTS = ServiceTimeouts(timeout_s=10, retries=1, retry_delay_s=0)


def ml_body(session_id: str, **changes) -> dict:
    return {**ANOMALY, "vehicle_id": CAR, "session_id": session_id, **changes}


@pytest.fixture
def entries(tmp_path):
    path = write_vehicles(
        tmp_path / "vehicles.json",
        [
            entry(
                CAR,
                [
                    recorded("S-0006", "2026-11-19T14:50:00+03:00"),
                    recorded("S-0004", "2026-10-08T07:20:00+03:00"),
                ],
            ),
            entry("P456AT178", [recorded("S-0001", "2026-10-17T17:20:00+03:00")]),
            entry("EMPTY"),
        ],
    )
    return load_vehicles(path)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "post.db"


@pytest.fixture
def factory(db_path):
    engine, factory = prepare_database(f"sqlite:///{db_path}", Decimal("1"))
    yield factory
    engine.dispose()


@pytest.fixture
def post(factory, entries):
    return DbPostStation(factory, JsonVehicleRegistry(entries))


def diagnose(post, service: FakeService, vehicle_id: str = CAR):
    async def run():
        async with service.client() as client:
            ml = HttpMlAdapter(client, ML_TIMEOUTS, _no_sleep)
            return await run_diagnosis(post, ml, vehicle_id)

    return asyncio.run(run())


async def _no_sleep(seconds: float) -> None:
    return None


def test_station_satisfies_the_interface(post):
    assert isinstance(post, PostStation)


def test_first_diagnosis_gets_last_check_second_is_exhausted_reset_gives_last_again(post):
    first = diagnose(post, FakeService(reply(200, ml_body("S-0006"))))
    second = diagnose(post, FakeService(reply(200, ml_body("S-0006"))))
    post.reset(CAR)
    third = diagnose(post, FakeService(reply(200, ml_body("S-0006"))))

    assert first.check.session_id == "S-0006"
    assert isinstance(first.result, Ok)
    assert second.exhausted and second.result is None
    assert third.check.session_id == "S-0006"


def test_ml_gets_the_issued_session_id(post):
    service = FakeService(reply(200, ml_body("S-0006")))

    diagnose(post, service)

    assert service.requests[0].content == b'{"vehicle_id":"M333YK47","session_id":"S-0006"}'


@pytest.mark.parametrize(
    ("steps", "scenario"),
    [
        ((reply(404),), "S40"),
        ((timeout(),), "S42"),
        ((refused(),), "S42"),
        ((reply(500),), "S42"),
    ],
)
def test_s40_and_s42_keep_the_check_for_the_next_diagnosis(post, steps, scenario):
    failed = diagnose(post, FakeService(*steps))
    again = diagnose(post, FakeService(reply(200, ml_body("S-0006"))))

    assert isinstance(failed.result, Failure)
    assert failed.result.scenario == scenario
    assert again.check.session_id == "S-0006"
    assert isinstance(again.result, Ok)


def test_s41_uses_up_the_check(post):
    broken = diagnose(post, FakeService(reply(200, ml_body("S-0006", anomaly_type=None))))

    assert broken.result.scenario is FailureScenario.BAD_RESPONSE
    assert diagnose(post, FakeService(reply(200, ml_body("S-0006")))).exhausted


def test_check_failed_uses_up_the_check(post):
    body = {**CHECK_FAILED, "vehicle_id": CAR, "session_id": "S-0006"}

    result = diagnose(post, FakeService(reply(200, body)))

    assert isinstance(result.result, Ok)
    assert diagnose(post, FakeService(reply(200, body))).exhausted


def test_has_checks_answers_before_recording_and_changes_nothing(post):
    assert post.has_checks(CAR) is True
    assert post.has_checks(CAR) is True
    post.mark_used(CAR)
    assert post.has_checks(CAR) is False
    assert post.has_checks("EMPTY") is False
    assert post.has_checks("UNKNOWN") is False


def test_flag_survives_backend_restart(db_path, entries):
    engine, factory = prepare_database(f"sqlite:///{db_path}", Decimal("1"))
    DbPostStation(factory, JsonVehicleRegistry(entries)).mark_used(CAR)
    engine.dispose()

    engine, factory = prepare_database(f"sqlite:///{db_path}", Decimal("1"))
    try:
        assert DbPostStation(factory, JsonVehicleRegistry(entries)).has_checks(CAR) is False
    finally:
        engine.dispose()


def test_reset_one_vehicle_and_whole_fleet_touch_only_the_flag(post, factory, entries):
    import_history(factory, entries)
    post.mark_used(CAR)
    post.mark_used("P456AT178")

    post.reset(CAR)
    assert post.has_checks(CAR) is True
    assert post.has_checks("P456AT178") is False

    post.reset()
    assert post.has_checks("P456AT178") is True
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(DiagnosticSession)) == 1
        assert session.scalar(select(func.count()).select_from(Check)) == 1
