from collections.abc import AsyncIterator

from app.adapters.result import FailureScenario
from app.agent.stream import DONE, TEXT, sse
from app.spend.ledger import SpendLedger

# Лимит исчерпан при расходе ≥ лимита; проверка — на входе обращения, начатое доходит до конца
LIMIT_SCENARIO = FailureScenario.LIMIT_EXCEEDED.value
LIMIT_REASON = "limit_exceeded"


def limit_exceeded(ledger: SpendLedger) -> bool:
    return ledger.report().exceeded


async def limit_stream(texts: dict[str, str]) -> AsyncIterator[str]:
    """Ответ агента вместо вызова LLM и ML: текст S44 тем же потоком SSE, без HTTP-ошибки."""
    yield sse(
        TEXT, {"text": texts[f"scenario.{LIMIT_SCENARIO}.action"], "scenario": LIMIT_SCENARIO}
    )
    yield sse(DONE, {"steps": 0, "limit_reached": False})
