import asyncio
import dataclasses

import pytest

from app.adapters.assembly import Adapters, build_adapters
from app.adapters.parts import StubPartsSupplier
from app.adapters.ports import (
    MlAdapter,
    PartsSupplier,
    PostStation,
    ToirAdapter,
    VehicleRegistry,
)
from app.adapters.result import Failure, FailureScenario, Ok, Result


class FakeMl:
    async def diagnose(self, vehicle_id, session_id):
        return Ok({"vehicle_id": vehicle_id, "session_id": session_id})


class FakeToir:
    async def create_ticket(self, body):
        return Ok("TKT-0001")


class FakeRegistry:
    def vehicles(self):
        return []

    def card(self, vehicle_id):
        return None

    def checks(self, vehicle_id):
        return []


class FakePost:
    def issue(self, vehicle_id):
        return None

    def mark_used(self, vehicle_id):
        pass

    def has_checks(self, vehicle_id):
        return False

    def reset(self, vehicle_id=None):
        pass


def test_fakes_satisfy_interfaces():
    assert isinstance(FakeMl(), MlAdapter)
    assert isinstance(FakeToir(), ToirAdapter)
    assert isinstance(FakeRegistry(), VehicleRegistry)
    assert isinstance(FakePost(), PostStation)
    assert isinstance(StubPartsSupplier(), PartsSupplier)


def test_build_adapters_picks_implementations_in_one_place():
    adapters = build_adapters(
        ml=FakeMl(), toir=FakeToir(), registry=FakeRegistry(), post=FakePost()
    )
    assert isinstance(adapters, Adapters)
    assert isinstance(adapters.parts, StubPartsSupplier)
    assert {f.name for f in dataclasses.fields(adapters)} == {
        "ml",
        "toir",
        "registry",
        "post",
        "parts",
    }


def test_parts_stub_returns_empty_list():
    assert asyncio.run(StubPartsSupplier().find("F08", "ЯМЗ-236М2")) == []


def test_result_is_success_or_typed_failure():
    ok: Result[str] = Ok("TKT-0001")
    failure: Result[str] = Failure(FailureScenario.TOIR_FAILED, "unavailable", {"status_code": 503})
    assert ok.value == "TKT-0001"
    assert failure.scenario == "S43"
    assert failure.reason == "unavailable"
    assert failure.details == {"status_code": 503}


def test_failure_scenarios_cover_s40_to_s44():
    assert [s.value for s in FailureScenario] == ["S40", "S41", "S42", "S43", "S44"]


def test_result_is_immutable():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Ok("x").value = "y"
