"""Живая проверка `cache_control` через OpenRouter: без `OPENROUTER_API_KEY` пропускается.

Запуск: `OPENROUTER_API_KEY=... uv run pytest tests/test_llm_cache_live.py -s`.
"""

import asyncio

import httpx
import pytest

from app.llm.openrouter import OpenRouterClient
from tests.conftest import LIVE_API_KEY

pytestmark = pytest.mark.skipif(not LIVE_API_KEY, reason="нужен OPENROUTER_API_KEY")


def test_second_request_reads_prefix_from_cache():
    # Префикс длиннее порога кэша Haiku 4.5 (4096 токенов)
    system = "Справочная строка для проверки кэша. " * 700
    messages = [{"role": "system", "content": system}, {"role": "user", "content": "Ответь: ок"}]

    async def run():
        async with httpx.AsyncClient(base_url="https://openrouter.ai/api/v1") as http:
            client = OpenRouterClient(http, LIVE_API_KEY, timeout_s=60)
            first = await client.complete("anthropic/claude-haiku-4.5", messages)
            second = await client.complete("anthropic/claude-haiku-4.5", messages)
            return first.usage, second.usage

    first, second = asyncio.run(run())
    print(f"cache check: first={first} second={second}")
    assert second.cached_tokens > 0
