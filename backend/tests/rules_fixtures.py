"""Проверки и карточки ТС из vehicles.json мока для тестов правил сценариев."""

from pathlib import Path

from app.adapters.vehicles import VehicleCard
from app.config.fleet_groups import FleetGroupsConfig
from app.config.loader import CONFIG_DIR
from app.config.scenarios import ScenariosConfig
from app.config.yaml_files import load_yaml_files
from app.rules.result import ScenarioResult


def card(vehicle_id: str, fuel: str, engine_model: str) -> VehicleCard:
    return VehicleCard(
        vehicle_id=vehicle_id,
        garage_no="Г-1",
        make="марка",
        model=None,
        vehicle_type="грузовой автомобиль",
        engine_model=engine_model,
        fuel=fuel,
    )


def check(
    session_id: str,
    status: str,
    code: str | None = None,
    confidence: float | None = None,
    score: float | None = None,
    signal: str = "good",
    vehicle_id: str = "X000XX00",
) -> dict:
    return {
        "vehicle_id": vehicle_id,
        "session_id": session_id,
        "status": status,
        "anomaly_type": code,
        "anomaly_title": f"узел {code}" if code else None,
        "anomaly_score": score,
        "confidence": confidence,
        "signal_quality": signal,
        "description": "",
        "model_version": "mock-v1",
    }


DIESEL_236 = card("P456AT178", "дизель", "ЯМЗ-236М2")
DIESEL_536 = card("O658MX98", "дизель", "ЯМЗ-536")
PETROL_5234 = card("Y652CK98", "бензин", "ЗМЗ-5234.10")
PETROL_40905 = card("K484EP47", "бензин", "ЗМЗ-40905.10")

# Записанные проверки из vehicles.json
S0001 = check("S-0001", "normal", confidence=0.81, score=0.05)
S0003 = check("S-0003", "check_failed", signal="bad")
S0011 = check("S-0011", "anomaly", "F02", 0.84, 0.86)
S0021 = check("S-0021", "anomaly", "F14", 0.66, 0.69, "warning")
S0059 = check("S-0059", "anomaly", "F09", 0.70, 0.88)
S0061 = check("S-0061", "anomaly", "F01", 0.71, 0.63)
S0062 = check("S-0062", "check_failed", signal="bad")
S0063 = check("S-0063", "anomaly", "F01", 0.53, 0.77, "warning")
S0079 = check("S-0079", "anomaly", "F13", 0.91, 0.61)
S0087 = check("S-0087", "anomaly", "F12", 0.94, 0.60)
S0132 = check("S-0132", "anomaly", "F08", 0.86, 0.67)
S0159 = check("S-0159", "anomaly", "F03", 0.88, 0.80)
S0178 = check("S-0178", "anomaly", "F03", 0.52, 0.65, "warning")
S0187 = check("S-0187", "normal", confidence=0.83, score=0.16)
S0189 = check("S-0189", "anomaly", "F02", 0.91, 0.91)
S0190 = check("S-0190", "anomaly", "F02", 0.86, 0.85)
# Пример из контракта /diagnose
CONTRACT_EXAMPLE = check("S-0005", "anomaly", "F08", 0.73, 0.76)


def repository_rules(config_dir: Path = CONFIG_DIR) -> tuple[ScenariosConfig, FleetGroupsConfig]:
    files, errors = load_yaml_files(
        config_dir, {"scenarios.yaml": ScenariosConfig, "fleet-groups.yaml": FleetGroupsConfig}
    )
    assert not errors
    return files["scenarios.yaml"], files["fleet-groups.yaml"]


def edited_rules(
    tmp_path: Path, name: str, old: str, new: str
) -> tuple[ScenariosConfig, FleetGroupsConfig]:
    """Правила репозитория с одной правкой в YAML-файле `name`."""
    for file in ("scenarios.yaml", "fleet-groups.yaml"):
        text = (CONFIG_DIR / file).read_text(encoding="utf-8")
        if file == name:
            assert old in text
            text = text.replace(old, new, 1)
        (tmp_path / file).write_text(text, encoding="utf-8")
    return repository_rules(tmp_path)


def stored(scenario: str) -> ScenarioResult:
    """Сохранённый результат движка с одним сценарием, без модификаторов."""
    return ScenarioResult(
        scenario=scenario,
        base=scenario,
        modifiers=(),
        action=f"scenario.{scenario}.action",
        ticket="none",
        urgency=None,
        notify_chief=False,
    )
