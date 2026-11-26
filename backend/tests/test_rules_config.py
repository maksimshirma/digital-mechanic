import shutil
from pathlib import Path

import pytest

from app.config.errors import ConfigError
from app.config.fleet_groups import FleetGroupsConfig
from app.config.loader import CONFIG_DIR, load_config
from app.config.scenarios import ScenariosConfig

RULE_FILES = ("scenarios.yaml", "fleet-groups.yaml")
SCHEMAS = {"scenarios.yaml": ScenariosConfig, "fleet-groups.yaml": FleetGroupsConfig}


def copy_rules(config_dir: Path) -> Path:
    for name in RULE_FILES:
        shutil.copy(CONFIG_DIR / name, config_dir / name)
    return config_dir


def edit(config_dir: Path, name: str, old: str, new: str) -> None:
    path = config_dir / name
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def errors_of(config_dir: Path) -> list[str]:
    with pytest.raises(ConfigError) as error:
        load_config(config_dir=config_dir, schemas=SCHEMAS, _env_file=None)
    return error.value.lines


def test_repository_rules_have_starting_values():
    config = load_config(config_dir=CONFIG_DIR, _env_file=None)

    rules = config.file("scenarios.yaml", ScenariosConfig)
    assert (rules.thresholds.confidence.high, rules.thresholds.confidence.medium) == (0.70, 0.50)
    assert (rules.thresholds.score.high, rules.thresholds.score.medium) == (0.80, 0.50)
    assert rules.critical_codes == ["F02", "F03"]
    assert rules.fuel_codes == {"F08": ["дизель"], "F12": ["бензин"], "F13": ["бензин"]}
    assert rules.precedence == ["S19", "S20", "S16", "S17", "S15"]
    expected = {"S00", "S02", "S10", "S11", "S13", "S14", "S15", "S16", "S17", "S19", "S20"}
    expected |= {"S30", "S40", "S41", "S42", "S43", "S44"}
    assert set(rules.scenarios) == expected
    assert rules.scenarios["S13"].ticket == "offer_with_warning"
    assert rules.scenarios["S17"].urgency == "bump"
    assert [s for s, p in rules.scenarios.items() if p.notify_chief] == ["S19"]

    groups = config.file("fleet-groups.yaml", FleetGroupsConfig)
    assert (groups.window, groups.defect_checks, groups.min_checks) == (5, 3, 1)
    assert groups.critical_scenarios == ["S10", "S16"]


@pytest.mark.parametrize("name", RULE_FILES)
def test_unknown_key_is_an_error(tmp_path, name):
    copy_rules(tmp_path)
    with (tmp_path / name).open("a", encoding="utf-8") as file:
        file.write("extra_key: 1\n")

    [line] = errors_of(tmp_path)
    assert line.startswith(f"config/{name}: extra_key — ")


@pytest.mark.parametrize(
    ("old", "new", "field"),
    [
        ("high: 0.70", "high: 1.5", "thresholds.confidence.high"),
        ("critical_codes: [F02, F03]", "critical_codes: [F02, F15]", "critical_codes.1"),
        ("F08: [дизель]", "F99: [дизель]", "fuel_codes.F99.[key]"),
        ("precedence: [S19,", "precedence: [X19,", "precedence.0"),
        ("urgency: high", "urgency: urgent", "scenarios.S10.urgency"),
        ("ticket: offer,", "ticket: maybe,", "scenarios.S10.ticket"),
    ],
)
def test_invalid_scenarios_value_reports_file_and_field(tmp_path, old, new, field):
    edit(copy_rules(tmp_path), "scenarios.yaml", old, new)

    [line] = errors_of(tmp_path)
    assert line.startswith(f"config/scenarios.yaml: {field} — ")


@pytest.mark.parametrize(
    ("old", "new", "field"),
    [
        ("window: 5", "window: 0", "window"),
        ("defect_checks: 3", "defect_checks: 0", "defect_checks"),
        ("min_checks: 1", "min_checks: -1", "min_checks"),
        ("[S10, S16]", "[S10, quarantine]", "critical_scenarios.1"),
    ],
)
def test_invalid_groups_value_reports_file_and_field(tmp_path, old, new, field):
    edit(copy_rules(tmp_path), "fleet-groups.yaml", old, new)

    [line] = errors_of(tmp_path)
    assert line.startswith(f"config/fleet-groups.yaml: {field} — ")
