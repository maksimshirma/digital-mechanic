from pydantic import BaseModel

from app.config.external_services import ExternalServices
from app.config.fleet_groups import FleetGroupsConfig
from app.config.scenarios import ScenariosConfig

# Файлы config/ и их схемы. Новый файл — одна строка здесь.
# Схемы строгие (extra="forbid"): опечатка в ключе ловится при старте.
SCHEMAS: dict[str, type[BaseModel]] = {
    "external-services.yaml": ExternalServices,
    "scenarios.yaml": ScenariosConfig,
    "fleet-groups.yaml": FleetGroupsConfig,
}
