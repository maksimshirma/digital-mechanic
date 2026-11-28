import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from app.agent.loop import AgentResult, Emit
from app.agent.verdict import VerdictRejected
from app.llm.client import LlmUnavailable

logger = logging.getLogger(__name__)

# События потока: status — шаг или инструмент, text — ответ, done — конец, error — сбой
STATUS, TEXT, DONE, ERROR = "status", "text", "done", "error"


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream_events(
    run: Callable[[Emit], Awaitable[AgentResult]], interrupted_text: str
) -> AsyncIterator[str]:
    """Цикл агента как поток SSE: статусы шагов по мере работы, затем текст ответа и `done`.

    Любой сбой — событие `error` и конец потока; сессия остаётся как есть. Недоступность LLM
    несёт свой текст, остальные сбои и обрыв — «ответ прерван, повторите».
    """
    queue: asyncio.Queue[tuple[str, dict] | None] = asyncio.Queue()

    async def emit(kind: str, data: dict) -> None:
        await queue.put((kind, data))

    async def produce() -> None:
        try:
            result = await run(emit)
            payload = {"text": result.text}
            if result.verdict is not None:
                payload["verdict"] = result.verdict
            if result.ticket is not None:
                payload["ticket"] = result.ticket
            if result.figures:
                payload["figures"] = result.figures
            await queue.put((TEXT, payload))
            await queue.put((DONE, {"steps": result.steps, "limit_reached": result.limit_reached}))
        except (LlmUnavailable, VerdictRejected) as error:
            await queue.put((ERROR, {"message": error.message}))
        except Exception:
            logger.exception("цикл агента прервался")
            await queue.put((ERROR, {"message": interrupted_text}))
        finally:
            await queue.put(None)

    task = asyncio.create_task(produce())
    try:
        while (item := await queue.get()) is not None:
            yield sse(*item)
    finally:
        # Клиент закрыл соединение: цикл останавливается, сессия не затронута
        task.cancel()
