from collections.abc import Awaitable, Callable

from app.agent.loop import AgentLoop, AgentResult, Emit, silent_emit
from app.llm.types import Message

# (история, новое сообщение механика) -> сообщения запроса к модели
BuildMessages = Callable[[list[Message], Message], list[Message]]


def plain_messages(history: list[Message], user_message: Message) -> list[Message]:
    return [*history, user_message]


class AgentEntry:
    """Единственный вход в цикл агента: кнопка «Получить результат» и вопрос в чате.

    Кнопка — то же сообщение механика, что и вопрос, с фиксированным текстом: путь один,
    различается только входное сообщение.
    """

    def __init__(
        self,
        loop: AgentLoop,
        button_text: str,
        build_messages: BuildMessages = plain_messages,
        finalize_button: Callable[[AgentResult], Awaitable[AgentResult]] | None = None,
        finalize_chat: Callable[[AgentResult], Awaitable[AgentResult]] | None = None,
    ) -> None:
        self._loop = loop
        self._button_text = button_text
        self._build_messages = build_messages
        self._finalize_button = finalize_button
        self._finalize_chat = finalize_chat

    async def get_result(self, history: list[Message], emit: Emit = silent_emit) -> AgentResult:
        result = await self._run(self._button_text, history, None, emit)
        return await self._finalize_button(result) if self._finalize_button else result

    async def ask(
        self,
        text: str,
        history: list[Message],
        images: list[str] | None = None,
        emit: Emit = silent_emit,
    ) -> AgentResult:
        result = await self._run(text, history, images, emit)
        return await self._finalize_chat(result) if self._finalize_chat else result

    async def _run(
        self, text: str, history: list[Message], images: list[str] | None, emit: Emit
    ) -> AgentResult:
        user_message = user_content(text, images)
        return await self._loop.run(self._build_messages(history, user_message), emit)


def user_content(text: str, images: list[str] | None = None) -> Message:
    """Сообщение механика; фото — data URL или ссылки — идут в том же сообщении."""
    if not images:
        return {"role": "user", "content": text}
    parts: list[dict] = [{"type": "text", "text": text}]
    parts += [{"type": "image_url", "image_url": {"url": url}} for url in images]
    return {"role": "user", "content": parts}
