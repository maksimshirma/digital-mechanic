from app.adapters.ports import MlAdapter
from app.adapters.result import Result
from app.db.models import SpendKind
from app.llm.types import LlmReply, Message
from app.spend.ledger import SpendLedger, llm_cost

# Ответ ML, за который списывается цена вызова; таймаут, отказ соединения и 5xx — не списываются
PAID_OUTCOME = "200"


class MeteredLlm:
    """Клиент LLM с учётом: каждый полученный ответ — запись с ценой; ошибки не списываются."""

    def __init__(
        self,
        llm,
        ledger: SpendLedger,
        kind: SpendKind = SpendKind.LLM,
        session_id: int | None = None,
    ) -> None:
        self._llm = llm
        self._ledger = ledger
        self._kind = kind
        self._session_id = session_id

    async def complete(self, messages: list[Message], tools: list[dict] | None = None) -> LlmReply:
        reply = await self._llm.complete(messages, tools)
        self._ledger.record(
            self._kind, llm_cost(reply.usage, self._ledger.limits), self._session_id
        )
        return reply


class MeteredMl:
    """Адаптер ML с учётом: каждая попытка, получившая ответ 200 (в том числе `check_failed`)."""

    def __init__(self, ml: MlAdapter, ledger: SpendLedger, session_id: int | None = None) -> None:
        self._ml = ml
        self._ledger = ledger
        self._session_id = session_id

    async def diagnose(self, vehicle_id: str, session_id: str) -> Result[dict]:
        result = await self._ml.diagnose(vehicle_id, session_id)
        paid = sum(1 for attempt in result.attempts if attempt.outcome == PAID_OUTCOME)
        for _ in range(paid):
            self._ledger.record(SpendKind.ML, self._ledger.limits.ml_call_price, self._session_id)
        return result
