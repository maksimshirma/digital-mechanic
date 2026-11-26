from pydantic import BaseModel

from app.config.agent import AgentConfig
from app.config.paths import PROJECT_ROOT
from app.config.texts import LOCALES_PATH

AGENT = "agent.yaml"
TEXTS_SOURCE = LOCALES_PATH.relative_to(PROJECT_ROOT).as_posix()


def check_agent(files: dict[str, BaseModel], texts: dict[str, str]) -> list[str]:
    """Язык агента из config/agent.yaml должен быть описан в словаре текстов."""
    config = files.get(AGENT)
    if not isinstance(config, AgentConfig):
        return []
    key = f"agent.language.{config.language}"
    if key not in texts:
        return [f"config/{AGENT}: language — ключа «{key}» нет в {TEXTS_SOURCE}"]
    return []
