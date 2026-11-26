from pathlib import Path

import pytest

from app.adapters.ports import VehicleRegistry
from app.adapters.registry import JsonVehicleRegistry
from app.config.errors import ConfigError
from app.db.history_import import load_vehicles
from tests.test_history_import import entry, recorded, write_vehicles

REAL_VEHICLES = (
    Path(__file__).resolve().parents[2].parent
    / "neurodvs_hackathon_mock_2026-11-16/data/vehicles.json"
)


@pytest.fixture
def registry(tmp_path):
    path = write_vehicles(
        tmp_path / "vehicles.json",
        [
            entry(
                "M333YK47",
                [
                    recorded("S-0006", "2026-11-19T14:50:00+03:00"),
                    recorded("S-0004", "2026-10-08T07:20:00+03:00"),
                    recorded("S-0005", "2026-10-29T15:20:00+03:00"),
                ],
                model=None,
                fuel="бензин",
            ),
            entry("P456AT178", [recorded("S-0001", "2026-10-17T17:20:00+03:00")]),
        ],
    )
    return JsonVehicleRegistry(load_vehicles(path))


def test_registry_satisfies_the_interface(registry):
    assert isinstance(registry, VehicleRegistry)


def test_card_has_all_fields_and_allows_null_model(registry):
    card = registry.card("M333YK47")

    assert card.model_dump() == {
        "vehicle_id": "M333YK47",
        "garage_no": "Г-101",
        "make": "МАЗ",
        "model": None,
        "vehicle_type": "грузовой автомобиль",
        "engine_model": "ЯМЗ-236М2",
        "fuel": "бензин",
    }
    assert [c.vehicle_id for c in registry.vehicles()] == ["M333YK47", "P456AT178"]


def test_unknown_vehicle_is_not_found(registry):
    assert registry.card("X000XX00") is None
    assert registry.checks("X000XX00") == []


def test_vehicle_id_is_case_sensitive(registry):
    assert registry.card("m333yk47") is None


def test_checks_are_sorted_by_checked_at(registry):
    assert [c.session_id for c in registry.checks("M333YK47")] == ["S-0004", "S-0005", "S-0006"]


def test_checks_are_validated_by_schema_only(tmp_path):
    # Поля ответа ML не проверяются правилами контракта: это дело адаптера ML
    odd = recorded("S-1", "2026-10-08T07:20:00+03:00", status="anomaly", anomaly_type="ZZ")
    path = write_vehicles(tmp_path / "vehicles.json", [entry("A", [odd])])

    assert JsonVehicleRegistry(load_vehicles(path)).checks("A")[0].status == "anomaly"


def test_duplicate_vehicle_id_is_reported_with_file_and_field(tmp_path):
    path = write_vehicles(tmp_path / "vehicles.json", [entry("A"), entry("B"), entry("A")])

    with pytest.raises(ConfigError) as error:
        load_vehicles(path)

    assert error.value.lines == ["vehicles.json: vehicles.2.vehicle_id — повтор «A»"]


def test_duplicate_session_id_inside_vehicle_is_reported(tmp_path):
    sessions = [
        recorded("S-1", "2026-10-08T07:20:00+03:00"),
        recorded("S-1", "2026-10-09T07:20:00+03:00"),
    ]
    path = write_vehicles(tmp_path / "vehicles.json", [entry("A", sessions)])

    with pytest.raises(ConfigError) as error:
        load_vehicles(path)

    assert error.value.lines == [
        "vehicles.json: vehicles.0.sessions.1.session_id — повтор «S-1» у ТС A"
    ]


def test_same_session_id_in_different_vehicles_is_allowed(tmp_path):
    check = recorded("S-1", "2026-10-08T07:20:00+03:00")
    path = write_vehicles(tmp_path / "vehicles.json", [entry("A", [check]), entry("B", [check])])

    assert len(load_vehicles(path)) == 2


def test_missing_card_field_is_reported_with_file_and_field(tmp_path):
    broken = entry("A")
    del broken["engine_model"]
    path = write_vehicles(tmp_path / "vehicles.json", [broken])

    with pytest.raises(ConfigError) as error:
        load_vehicles(path)

    assert error.value.lines == ["vehicles.json: vehicles.0.engine_model — не задано"]


@pytest.mark.skipif(not REAL_VEHICLES.is_file(), reason="нет файла мока")
def test_real_vehicles_file_loads():
    registry = JsonVehicleRegistry(load_vehicles(REAL_VEHICLES))

    assert len(registry.vehicles()) == 50
    assert sum(1 for card in registry.vehicles() if card.model is None) == 12
    assert all(registry.checks(card.vehicle_id) for card in registry.vehicles())
