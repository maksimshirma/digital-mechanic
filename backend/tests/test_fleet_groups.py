from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.db.bootstrap import prepare_database
from app.db.checks import add_check
from app.db.sessions import create_session
from app.rules.engine import PastCheck, ScenarioEngine
from app.rules.fleet_groups import FleetGroup, fleet_groups
from tests.rules_fixtures import (
    S0001,
    S0003,
    S0021,
    S0079,
    S0159,
    card,
    check,
    edited_rules,
    repository_rules,
)

DIESEL = card("A001AA01", "дизель", "ЯМЗ-536")
PETROL = card("B002BB02", "бензин", "ЗМЗ-40905.10")
IDLE = card("C003CC03", "дизель", "ЯМЗ-236М2")

S10 = check("S-10", "anomaly", "F09", 0.9, 0.9)
S11 = check("S-11", "anomaly", "F01", 0.9, 0.6)
S11_HIGH = check("S-12", "anomaly", "F05", 0.9, 0.7)


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'groups.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


class Fleet:
    """Проверки ТС через движок, по дню на проверку; история — уже сохранённые."""

    def __init__(self, db, engine: ScenarioEngine) -> None:
        self.db = db
        self.engine = engine
        self.history: dict[str, list[PastCheck]] = {}
        self.day = 0

    def record(self, vehicle, response: dict, search=None) -> None:
        history = self.history.setdefault(vehicle.vehicle_id, [])
        result = self.engine.decide(response, vehicle, history, search)
        session = create_session(self.db, vehicle.vehicle_id)
        saved = add_check(self.db, session, {**response, "vehicle_id": vehicle.vehicle_id}, result)
        self.day += 1
        saved.checked_at = datetime(2026, 10, 1, tzinfo=UTC) + timedelta(days=self.day)
        self.db.commit()
        history.insert(0, PastCheck(response, result))


@pytest.fixture
def fleet(db) -> Fleet:
    return Fleet(db, ScenarioEngine(*repository_rules()))


def groups_of(db, config=None, cards=(DIESEL, PETROL, IDLE)):
    config = config or repository_rules()[1]
    return {item.vehicle_id: item for item in fleet_groups(db, list(cards), config)}


def test_group_changes_after_each_new_check(db, fleet):
    fleet.record(DIESEL, S0001)
    assert groups_of(db)[DIESEL.vehicle_id].group is FleetGroup.NORMAL

    fleet.record(DIESEL, S10)
    assert groups_of(db)[DIESEL.vehicle_id].group is FleetGroup.QUARANTINE

    fleet.record(DIESEL, S0001)
    item = groups_of(db)[DIESEL.vehicle_id]
    assert (item.group, item.defects) == (FleetGroup.ATTENTION, 1)


def test_critical_code_without_manual_data_gives_quarantine(db, fleet):
    fleet.record(PETROL, S0159, search=lambda *_: False)

    assert fleet.history[PETROL.vehicle_id][0].result.scenario == "S20"
    assert groups_of(db)[PETROL.vehicle_id].group is FleetGroup.QUARANTINE


def test_defects_in_n_checks_give_quarantine(db, fleet):
    for response in (S11, S0001, S11_HIGH, S0001, S11):
        fleet.record(DIESEL, response)

    item = groups_of(db)[DIESEL.vehicle_id]
    assert (item.group, item.defects) == (FleetGroup.QUARANTINE, 3)


def test_changing_n_or_m_in_yaml_changes_groups(db, fleet, tmp_path):
    for response in (S11, S0001, S11_HIGH, S11, S0001):
        fleet.record(DIESEL, response)
    assert groups_of(db)[DIESEL.vehicle_id].group is FleetGroup.QUARANTINE

    higher_n = edited_rules(tmp_path, "fleet-groups.yaml", "defect_checks: 3", "defect_checks: 4")
    assert groups_of(db, higher_n[1])[DIESEL.vehicle_id].group is FleetGroup.ATTENTION

    narrow = edited_rules(tmp_path, "fleet-groups.yaml", "window: 5", "window: 2")
    item = groups_of(db, narrow[1])[DIESEL.vehicle_id]
    assert (item.group, item.defects) == (FleetGroup.ATTENTION, 1)


def test_vehicle_without_checks_has_insufficient_data(db):
    item = groups_of(db)[IDLE.vehicle_id]

    assert (item.group, item.urgency, item.last_checked_at, item.defects) == (
        FleetGroup.INSUFFICIENT_DATA,
        None,
        None,
        0,
    )


def test_only_invalid_checks_give_insufficient_data(db, fleet):
    fleet.record(DIESEL, S0003)
    fleet.record(DIESEL, {**S0079})

    item = groups_of(db)[DIESEL.vehicle_id]
    assert (item.group, item.notify_chief) == (FleetGroup.INSUFFICIENT_DATA, True)


def test_fewer_valid_checks_than_min_checks(db, fleet, tmp_path):
    rules = edited_rules(tmp_path, "fleet-groups.yaml", "min_checks: 1", "min_checks: 2")
    fleet.record(DIESEL, S11)
    fleet.record(PETROL, S10)

    groups = groups_of(db, rules[1])
    assert groups[DIESEL.vehicle_id].group is FleetGroup.INSUFFICIENT_DATA
    # Критичная последняя важнее нехватки истории
    assert groups[PETROL.vehicle_id].group is FleetGroup.QUARANTINE


def test_s14_is_not_a_defect(db, fleet):
    fleet.record(DIESEL, S0021)

    item = groups_of(db)[DIESEL.vehicle_id]
    assert (item.group, item.defects) == (FleetGroup.NORMAL, 0)


def test_priority_list_order(db, fleet):
    other = card("D004DD04", "дизель", "ЯМЗ-536")
    fresh = card("E005EE05", "дизель", "ЯМЗ-536")
    fleet.record(DIESEL, S10)  # карантин, high
    fleet.record(PETROL, S11)  # внимание, medium
    fleet.record(other, S11_HIGH)  # внимание, medium, позже
    fleet.record(fresh, S0001)  # норма

    order = [
        item.vehicle_id
        for item in fleet_groups(db, [fresh, IDLE, PETROL, other, DIESEL], repository_rules()[1])
    ]

    assert order == [
        DIESEL.vehicle_id,
        other.vehicle_id,
        PETROL.vehicle_id,
        IDLE.vehicle_id,
        fresh.vehicle_id,
    ]


def test_urgency_comes_from_last_valid_check(db, fleet):
    fleet.record(DIESEL, S10)
    fleet.record(DIESEL, S11)
    fleet.record(DIESEL, S0003)

    item = groups_of(db)[DIESEL.vehicle_id]
    assert item.urgency == "medium"
    assert item.last_checked_at == datetime(2026, 10, 4, tzinfo=UTC)
