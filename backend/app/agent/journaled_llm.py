from app.agent.loop import Llm
from app.journal.recorder import Journal
from app.journal.records import KIND_STEP, OUTCOME_TOOL_CALLS, step_content
from app.llm.types import LlmReply, Message

# Исход шага, не закрывающего обращение ответом: перегенерация по замечанию хука или вердикта
OUTCOME_REPAIR = "repair"


class JournaledLlm:
    """LLM, который пишет в журнал и цену, и вызовы после цикла: дозапрос черновика, перегенерации.

    Шаги цикла пишет сам цикл. Эти шаги идут не как ответ, чтобы не искажать цену ответа агента.
    """

    def __init__(self, llm: Llm, journal: Journal) -> None:
        self._llm = llm
        self._journal = journal

    async def complete(self, messages: list[Message], tools: list[dict] | None) -> LlmReply:
        reply = await self._llm.complete(messages, tools)
        calls = [
            {
                "name": call.get("function", {}).get("name", ""),
                "arguments": call.get("function", {}).get("arguments"),
                "observation": None,
            }
            for call in reply.message.get("tool_calls") or []
        ]
        content = step_content(
            model=reply.model,
            usage=reply.usage,
            thought=reply.message.get("content"),
            calls=calls,
            outcome=OUTCOME_TOOL_CALLS if calls else OUTCOME_REPAIR,
        )
        self._journal.record(KIND_STEP, content, self._journal.llm_price(reply.usage))
        return reply
