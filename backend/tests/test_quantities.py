from decimal import Decimal

import pytest
import yaml
from pydantic import ValidationError

from app.agent.quantities import Quantity, UnitTable
from app.config.errors import ConfigError
from app.config.loader import CONFIG_DIR, load_config
from app.config.units import UnitsConfig

UNITS = UnitsConfig.model_validate(
    yaml.safe_load((CONFIG_DIR / "units.yaml").read_text(encoding="utf-8"))
)
TABLE = UnitTable(UNITS)


def test_repository_units_are_registered_and_valid():
    config = load_config(config_dir=CONFIG_DIR, _env_file=None)

    assert "МПа" in config.file("units.yaml", UnitsConfig).units


def test_comma_and_point_are_the_same_number_and_synonyms_the_same_unit():
    assert TABLE.extract("давление 0,5 МПа") == TABLE.extract("pressure 0.5 MPa")
    assert TABLE.extract("0,50 МПа") == [Quantity(Decimal("0.5"), "МПа")]


def test_answer_number_matches_fragment_with_other_spelling():
    assert TABLE.missing("Давление не ниже 0,5 МПа", ["Oil pressure: 0.5 MPa at idle"]) == []


def test_numbers_without_unit_are_ignored():
    assert TABLE.extract("шаг 3, пункт 12, код F08, 2020 г.") == []


def test_different_value_or_unit_is_missing():
    missing = TABLE.missing("Зазор 0,5 мм и 90 °C", ["Зазор 0,15 мм, температура 90 МПа"])

    assert missing == [Quantity(Decimal("0.5"), "мм"), Quantity(Decimal("90"), "°C")]


def test_unit_must_end_at_word_boundary():
    assert TABLE.extract("5 минут") == []
    assert TABLE.extract("5 мин") == [Quantity(Decimal("5"), "мин")]
    assert TABLE.extract("5 мм") == [Quantity(Decimal("5"), "мм")]


def test_number_must_not_continue_another_token():
    assert TABLE.extract("деталь F08 мм") == []
    assert TABLE.extract("версия 1.2.3 мм") == []


def test_degrees_in_several_spellings():
    expected = [Quantity(Decimal("90"), "°C")]
    for text in ("90 °C", "90°C", "90 °С", "90 градусов"):
        assert TABLE.extract(text) == expected


def test_no_break_space_and_percent_is_not_a_unit():
    assert TABLE.extract("12\u00a0Н·м, 80%, 3 кВт") == [
        Quantity(Decimal("12"), "Н·м"),
        Quantity(Decimal("3"), "кВт"),
    ]


def test_missing_checks_every_fragment_and_removes_repeats():
    missing = TABLE.missing("2 мм, 2 мм, 3 мм", ["a 2 мм", "b 3 мм"])

    assert missing == []
    assert TABLE.missing("7 мм и 7 мм", ["a 2 мм"]) == [Quantity(Decimal("7"), "мм")]


def test_a_spelling_shared_by_two_units_is_an_error():
    with pytest.raises(ValidationError, match="записано у единиц"):
        UnitsConfig.model_validate({"units": {"мм": ["m"], "м": ["m"]}})


def test_empty_units_and_empty_spelling_are_errors():
    with pytest.raises(ValidationError):
        UnitsConfig.model_validate({"units": {}})
    with pytest.raises(ValidationError, match="пустое написание"):
        UnitsConfig.model_validate({"units": {"мм": [" "]}})


def test_broken_units_file_reports_file_and_field(tmp_path):
    (tmp_path / "units.yaml").write_text("units: [мм]\n", encoding="utf-8")

    with pytest.raises(ConfigError) as error:
        load_config(config_dir=tmp_path, schemas={"units.yaml": UnitsConfig}, _env_file=None)

    assert error.value.lines[0].startswith("config/units.yaml: units — ")
