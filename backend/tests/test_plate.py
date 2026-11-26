import pytest

from app.agent.plate import find_by_plate, normalize_plate
from tests.rules_fixtures import card

CARS = [card("M333YK47", "дизель", "ЯМЗ-236М2"), card("P456AT178", "дизель", "ЯМЗ-536")]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("М333УК47", "M333YK47"),  # кириллица
        ("m333yk47", "M333YK47"),  # регистр
        ("М 333 УК 47", "M333YK47"),  # пробелы
        ("М333-УК-47", "M333YK47"),  # дефисы
        ("M333YK47", "M333YK47"),  # уже латиница
        ("АВЕКМНОРСТУХ", "ABEKMHOPCTYX"),  # все двенадцать букв
        ("М333УК47\n", "M333YK47"),
    ],
)
def test_normalization(raw, expected):
    assert normalize_plate(raw) == expected


def test_cyrillic_plate_finds_latin_card():
    lookup = find_by_plate("М333УК47", CARS)

    assert lookup.found and lookup.card.vehicle_id == "M333YK47"
    assert lookup.plate == "M333YK47"


def test_list_side_is_compared_in_the_same_form():
    cars = [card("М333УК47", "дизель", "ЯМЗ-236М2")]  # в списке кириллица

    assert find_by_plate("m333yk47", cars).found


def test_unknown_plate_gives_explicit_not_found():
    lookup = find_by_plate("А000АА00", CARS)

    assert not lookup.found and lookup.card is None
    assert lookup.plate == "A000AA00"


@pytest.mark.parametrize("raw", ["", "   ", "-"])
def test_empty_input_is_not_found(raw):
    assert not find_by_plate(raw, CARS).found
