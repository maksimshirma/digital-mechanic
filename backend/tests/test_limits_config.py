import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from app.config.errors import ConfigError
from app.config.limits import LimitsConfig
from app.config.loader import CONFIG_DIR, load_config

SCHEMAS = {"limits.yaml": LimitsConfig}


def copy_limits(config_dir: Path) -> Path:
    shutil.copy(CONFIG_DIR / "limits.yaml", config_dir / "limits.yaml")
    return config_dir


def edit(config_dir: Path, old: str, new: str) -> None:
    path = config_dir / "limits.yaml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def errors_of(config_dir: Path) -> list[str]:
    with pytest.raises(ConfigError) as error:
        load_config(config_dir=config_dir, schemas=SCHEMAS, cross_checks=[], _env_file=None)
    return error.value.lines


def test_repository_limits_have_starting_values():
    limits = load_config(config_dir=CONFIG_DIR, _env_file=None).file("limits.yaml", LimitsConfig)

    assert limits.period == "day"
    assert limits.timezone == "Europe/Moscow"
    assert limits.ml_call_price == Decimal("0.01")
    assert limits.warning_share == Decimal("0.8")
    assert limits.llm_price.input_per_1m > 0
    assert limits.llm_price.output_per_1m > 0
    assert limits.llm_price.cached_input_per_1m >= 0


def test_month_period_is_allowed(tmp_path):
    config_dir = copy_limits(tmp_path)
    edit(config_dir, "period: day", "period: month")

    limits = load_config(config_dir=config_dir, schemas=SCHEMAS, cross_checks=[], _env_file=None)

    assert limits.file("limits.yaml", LimitsConfig).period == "month"


@pytest.mark.parametrize(
    ("old", "new", "field"),
    [
        ("period: day", "period: week", "period"),
        ("timezone: Europe/Moscow", "timezone: Mars/Base", "timezone"),
        ("ml_call_price: 0.01", "ml_call_price: -1", "ml_call_price"),
        ("warning_share: 0.8", "warning_share: 1.5", "warning_share"),
        ("input_per_1m: 1.00", "input_per_1m: -1", "llm_price.input_per_1m"),
    ],
)
def test_invalid_value_reports_file_and_field(tmp_path, old, new, field):
    config_dir = copy_limits(tmp_path)
    edit(config_dir, old, new)

    assert any(line.startswith(f"config/limits.yaml: {field} — ") for line in errors_of(config_dir))


def test_unknown_key_is_an_error(tmp_path):
    config_dir = copy_limits(tmp_path)
    edit(config_dir, "period: day", "period: day\nperiods: day")

    assert any(line.startswith("config/limits.yaml: periods — ") for line in errors_of(config_dir))


def test_missing_file_is_an_error(tmp_path):
    assert any("limits.yaml" in line for line in errors_of(tmp_path))
