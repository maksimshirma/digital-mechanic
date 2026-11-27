from collections.abc import Callable

from pydantic import BaseModel

from app.config.agent import AgentConfig
from app.config.agent_checks import check_agent
from app.config.external_services import ExternalServices
from app.config.fleet_groups import FleetGroupsConfig
from app.config.glossary import GlossaryConfig
from app.config.limits import LimitsConfig
from app.config.manuals import ManualsConfig, RagConfig
from app.config.plain_language import PlainLanguageConfig
from app.config.rules_checks import check_rules
from app.config.scenarios import ScenariosConfig
from app.config.ticket_template import TicketTemplate
from app.config.units import UnitsConfig

# Файлы config/ и их схемы. Новый файл — одна строка здесь.
# Схемы строгие (extra="forbid"): опечатка в ключе ловится при старте.
SCHEMAS: dict[str, type[BaseModel]] = {
    "agent.yaml": AgentConfig,
    "external-services.yaml": ExternalServices,
    "scenarios.yaml": ScenariosConfig,
    "fleet-groups.yaml": FleetGroupsConfig,
    "glossary.yaml": GlossaryConfig,
    "limits.yaml": LimitsConfig,
    "manuals.yaml": ManualsConfig,
    "plain-language.yaml": PlainLanguageConfig,
    "rag.yaml": RagConfig,
    "ticket-template.yaml": TicketTemplate,
    "units.yaml": UnitsConfig,
}

# Проверки между файлами и словарём текстов: (файлы, тексты) -> строки ошибок «файл: поле — …»
CrossCheck = Callable[[dict[str, BaseModel], dict[str, str]], list[str]]
CROSS_CHECKS: list[CrossCheck] = [check_rules, check_agent]
