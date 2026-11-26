import copy

import httpx

from app.llm.types import LlmError, LlmReply, Message, Usage

BODY_EXCERPT = 300
CACHE_CONTROL = {"type": "ephemeral"}


def with_cache_control(messages: list[Message]) -> list[Message]:
    """Помечает последний блок system-сообщений границей кэша: всё до него — стабильный префикс."""
    result = copy.deepcopy(messages)
    last_system = max((i for i, m in enumerate(result) if m.get("role") == "system"), default=None)
    if last_system is None:
        return result
    content = result[last_system]["content"]
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    if blocks:
        blocks[-1] = {**blocks[-1], "cache_control": CACHE_CONTROL}
    result[last_system]["content"] = blocks
    return result


class OpenRouterClient:
    """Один запрос к OpenRouter (`POST /chat/completions`) без повторов.

    Повторы и запасная модель — в `LlmClient`. Сбой поднимается как `LlmError`.
    """

    def __init__(self, client: httpx.AsyncClient, api_key: str, timeout_s: float) -> None:
        self._client = client
        self._api_key = api_key
        self._timeout_s = timeout_s

    async def aclose(self) -> None:
        await self._client.aclose()

    async def complete(
        self,
        model: str,
        messages: list[Message],
        tools: list[dict] | None = None,
        *,
        cache_prefix: bool = True,
    ) -> LlmReply:
        if not self._api_key:
            raise LlmError("не задан OPENROUTER_API_KEY")
        body: dict = {
            "model": model,
            "messages": with_cache_control(messages) if cache_prefix else messages,
            "usage": {"include": True},
        }
        if tools:
            body["tools"] = tools
        try:
            response = await self._client.post(
                "/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=self._timeout_s,
            )
        except httpx.TimeoutException:
            raise LlmError("таймаут", retryable=True) from None
        except httpx.TransportError:
            raise LlmError("обрыв соединения", retryable=True) from None
        return _parse(response, model)


def _parse(response: httpx.Response, model: str) -> LlmReply:
    status = response.status_code
    if status != 200:
        excerpt = response.text[:BODY_EXCERPT]
        retryable = status == 429 or status >= 500
        raise LlmError(f"{status}: {excerpt}", status=status, retryable=retryable)
    try:
        body = response.json()
        message = body["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise LlmError("ответ не по формату OpenRouter", status=status) from None
    return LlmReply(
        message=message, usage=_usage(body.get("usage")), model=body.get("model", model)
    )


def _usage(raw: object) -> Usage:
    if not isinstance(raw, dict):
        return Usage()
    details = raw.get("prompt_tokens_details") or {}
    return Usage(
        prompt_tokens=raw.get("prompt_tokens", 0),
        completion_tokens=raw.get("completion_tokens", 0),
        cached_tokens=details.get("cached_tokens", 0),
        cache_write_tokens=details.get("cache_write_tokens", 0),
        cost_usd=raw.get("cost"),
    )
