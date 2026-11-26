import json
import shutil
from pathlib import Path

import pytest

from app.config.errors import ConfigError
from app.config.fleet_groups import FleetGroupsConfig
from app.config.loader import CONFIG_DIR, load_config
from app.config.scenarios import ScenariosConfig
from app.config.texts import LOCALES_PATH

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


def texts_file(tmp_path: Path, texts: dict | str) -> Path:
    path = tmp_path / "ru.json"
    path.write_text(texts if isinstance(texts, str) else json.dumps(texts), encoding="utf-8")
    return path


def errors_with_texts(config_dir: Path, locales_path: Path = LOCALES_PATH) -> list[str]:
    with pytest.raises(ConfigError) as error:
        load_config(
            config_dir=config_dir, schemas=SCHEMAS, locales_path=locales_path, _env_file=None
        )
    return error.value.lines


def test_texts_have_action_for_every_scenario():
    config = load_config(config_dir=CONFIG_DIR, _env_file=None)

    rules = config.file("scenarios.yaml", ScenariosConfig)
    for scenario, params in rules.scenarios.items():
        assert params.action == f"scenario.{scenario}.action"
        assert config.texts[params.action]


@pytest.mark.parametrize("level", ["confidence", "score"])
def test_medium_not_below_high_is_an_error(tmp_path, level):
    old = (
        "confidence: {high: 0.70, medium: 0.50}" if level == "confidence" else "score: {high: 0.80"
    )
    new = (
        "confidence: {high: 0.70, medium: 0.70}" if level == "confidence" else "score: {high: 0.40"
    )
    edit(copy_rules(tmp_path), "scenarios.yaml", old, new)

    [line] = errors_with_texts(tmp_path)
    assert line == f"config/scenarios.yaml: thresholds.{level} — medium должен быть меньше high"


def test_precedence_scenario_must_be_described(tmp_path):
    edit(copy_rules(tmp_path), "scenarios.yaml", "precedence: [S19,", "precedence: [S18,")

    assert errors_with_texts(tmp_path) == [
        "config/scenarios.yaml: precedence.0 — сценарий S18 не описан в scenarios"
    ]


def test_critical_scenario_must_be_described(tmp_path):
    edit(copy_rules(tmp_path), "fleet-groups.yaml", "[S10, S16]", "[S10, S12]")

    assert errors_with_texts(tmp_path) == [
        "config/fleet-groups.yaml: critical_scenarios.1 — сценарий S12"
        " не описан в config/scenarios.yaml"
    ]


def test_action_key_must_be_in_texts(tmp_path):
    copy_rules(tmp_path)
    texts = json.loads(LOCALES_PATH.read_text(encoding="utf-8"))
    del texts["scenario"]["S20"]

    assert errors_with_texts(tmp_path, texts_file(tmp_path, texts)) == [
        "config/scenarios.yaml: scenarios.S20.action — ключа «scenario.S20.action»"
        " нет в backend/app/locales/ru.json"
    ]


def test_broken_texts_file_is_an_error(tmp_path):
    copy_rules(tmp_path)

    [line] = errors_with_texts(tmp_path, texts_file(tmp_path, "{broken"))
    assert line.startswith("ru.json: не удалось прочитать — ")


def test_missing_texts_file_is_an_error(tmp_path):
    copy_rules(tmp_path)

    assert errors_with_texts(tmp_path, tmp_path / "ru.json") == ["ru.json — файл не найден"]


def test_s13_has_ticket_warning_key_and_text():
    config = load_config(config_dir=CONFIG_DIR, _env_file=None)

    rules = config.file("scenarios.yaml", ScenariosConfig)
    assert rules.scenarios["S13"].ticket_warning == "scenario.S13.ticket_warning"
    assert config.texts["scenario.S13.ticket_warning"]
    assert [s for s, p in rules.scenarios.items() if p.ticket_warning] == ["S13"]


def test_ticket_warning_key_must_exist_in_texts(tmp_path):
    edit(
        copy_rules(tmp_path),
        "scenarios.yaml",
        "ticket_warning: scenario.S13.ticket_warning",
        "ticket_warning: scenario.S13.nope",
    )

    [line] = errors_with_texts(tmp_path)
    assert line.startswith("config/scenarios.yaml: scenarios.S13.ticket_warning — ключа")
    assert "scenario.S13.nope" in line


def test_offer_with_warning_requires_ticket_warning(tmp_path):
    edit(
        copy_rules(tmp_path),
        "scenarios.yaml",
        ", ticket_warning: scenario.S13.ticket_warning",
        "",
    )

    [line] = errors_with_texts(tmp_path)
    assert line.startswith("config/scenarios.yaml: scenarios.S13.ticket_warning — ")
