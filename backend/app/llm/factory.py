import httpx

from app.config.settings import Settings
from app.llm.client import LlmClient
from app.llm.openrouter import OpenRouterClient

OPENROUTER_URL = "https://openrouter.ai/api/v1"


def build_llm_client(
    settings: Settings, texts: dict[str, str]
) -> tuple[LlmClient, httpx.AsyncClient]:
    """Клиент LLM по настройкам; вторым значением — HTTP-клиент, его закрывают при остановке."""
    http = httpx.AsyncClient(base_url=OPENROUTER_URL)
    transport = OpenRouterClient(
        http, settings.openrouter_api_key.get_secret_value(), settings.llm_timeout
    )
    client = LlmClient(
        transport, settings.llm_model, settings.llm_fallback_model, texts["llm.unavailable"]
    )
    return client, http
