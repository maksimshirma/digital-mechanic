from pydantic import BaseModel

from app.config.fleet_groups import FleetGroupsConfig
from app.config.paths import PROJECT_ROOT
from app.config.scenarios import ScenariosConfig
from app.config.texts import LOCALES_PATH

SCENARIOS = "scenarios.yaml"
GROUPS = "fleet-groups.yaml"
TEXTS_SOURCE = LOCALES_PATH.relative_to(PROJECT_ROOT).as_posix()


def check_rules(files: dict[str, BaseModel], texts: dict[str, str]) -> list[str]:
    """Проверки между файлами правил и словарём; без scenarios.yaml проверять нечего."""
    rules = files.get(SCENARIOS)
    if not isinstance(rules, ScenariosConfig):
        return []
    described = set(rules.scenarios)
    errors = [
        f"config/{SCENARIOS}: precedence.{index} — сценарий {scenario} не описан в scenarios"
        for index, scenario in enumerate(rules.precedence)
        if scenario not in described
    ]
    groups = files.get(GROUPS)
    if isinstance(groups, FleetGroupsConfig):
        errors += [
            f"config/{GROUPS}: critical_scenarios.{index} — сценарий {scenario}"
            f" не описан в config/{SCENARIOS}"
            for index, scenario in enumerate(groups.critical_scenarios)
            if scenario not in described
        ]
    errors += [
        f"config/{SCENARIOS}: scenarios.{scenario}.action — ключа «{params.action}»"
        f" нет в {TEXTS_SOURCE}"
        for scenario, params in rules.scenarios.items()
        if params.action not in texts
    ]
    errors += [
        f"config/{SCENARIOS}: scenarios.{scenario}.ticket_warning — ключа «{params.ticket_warning}»"
        f" нет в {TEXTS_SOURCE}"
        for scenario, params in rules.scenarios.items()
        if params.ticket_warning and params.ticket_warning not in texts
    ]
    errors += [
        f"config/{SCENARIOS}: scenarios.{scenario}.ticket_warning — нужен сценарию"
        f" с ticket: offer_with_warning"
        for scenario, params in rules.scenarios.items()
        if params.ticket == "offer_with_warning" and not params.ticket_warning
    ]
    return errors
