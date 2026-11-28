from dataclasses import replace

from app.agent.loop import AgentResult, Llm
from app.agent.plain import clean_codes
from app.agent.tools import ToolRegistry, dump
from app.hooks.response import (
    NO_DATA,
    ResponseHook,
    check_chat_answer,
    observations,
    step_fragments,
)

SEARCH_TOOL = "search_manual"
FORCED_CALL_ID = "search-first"


def _searched(messages: list[dict]) -> bool:
    """В цикле был поиск по руководствам или показ рисунков, пусть даже пустой."""
    return any("passages" in o or "figures" in o for o in observations(messages))


def _question(result: AgentResult) -> str | None:
    """Текст вопроса механика; вопрос с фото — None: фото описывается без руководства."""
    asked = result.conversation[len(result.conversation) - len(result.new_messages) - 1 :]
    content = asked[0].get("content") if asked and asked[0].get("role") == "user" else None
    return content.strip() or None if isinstance(content, str) else None


async def ensure_search(
    result: AgentResult, llm: Llm, registry: ToolRegistry, texts: dict[str, str]
) -> AgentResult:
    """Ответ в чате без поиска по руководствам не отдаётся как есть.

    Модель ответила, ни разу не поискав (например, на просьбу о мнении): код сам ищет вопрос
    по всем руководствам двигателя этого ТС и просит ответить только по найденному. Ответ
    «данных недостаточно» и вопрос с фото поиска не требуют.
    """
    if _searched(result.new_messages) or NO_DATA.search(result.text):
        return result
    question = _question(result)
    if question is None or SEARCH_TOOL not in registry.names:
        return result
    arguments = dump({"query": question})
    observation = await registry.execute(SEARCH_TOOL, arguments)
    call = {
        "id": FORCED_CALL_ID,
        "type": "function",
        "function": {"name": SEARCH_TOOL, "arguments": arguments},
    }
    added = [
        {"role": "assistant", "content": None, "tool_calls": [call]},
        {"role": "tool", "tool_call_id": FORCED_CALL_ID, "content": observation.text},
    ]
    # Ответ без поиска отбрасывается: вместо него — поиск и ответ по найденному
    base = result.conversation[:-1]
    request = [*base, *added, {"role": "user", "content": texts["agent.search_first"]}]
    reply = await llm.complete(request, None)
    text = (reply.message.get("content") or "").strip()
    answer = {"role": "assistant", "content": text}
    return replace(
        result,
        text=text,
        new_messages=[*result.new_messages[:-1], *added, answer],
        conversation=[*request, answer],
        usages=[*result.usages, reply.usage],
    )


def clean_chat(result: AgentResult, texts: dict[str, str]) -> AgentResult:
    """Коды `S..` и `F..` в ответе чата вырезает код."""
    return replace(result, text=clean_codes(result.text, texts))


async def finalize_chat(
    result: AgentResult, llm: Llm, texts: dict[str, str], hook: ResponseHook
) -> AgentResult:
    """Ответ в чате проходит хук: ссылки только из выдачи шага, числа только из цитат.

    Нарушение пишет тревогу и даёт одну перегенерацию. Нарушение повторилось — весь ответ
    заменяется на «данных недостаточно». Документы проверенных ссылок идут в цитаты сессии.
    """
    result = clean_chat(result, texts)
    fragments = step_fragments(result.new_messages)
    searched = _searched(result.new_messages)
    check = check_chat_answer(result.text, fragments, hook.units, searched)
    if check.ok:
        hook.cite(sorted({document for document, _ in check.cited}))
        return result
    hook.alerts.hook_denied(f"Ответ в чате не прошёл хук: {check.problem()}")
    repair = [
        *result.conversation,
        {"role": "user", "content": texts["agent.answer_repair"].format(problem=check.problem())},
    ]
    reply = await llm.complete(repair, None)
    text = (reply.message.get("content") or "").strip()
    text = clean_codes(text, texts)
    retry = check_chat_answer(text, fragments, hook.units, searched)
    usages = [*result.usages, reply.usage]
    if retry.ok and text:
        hook.cite(sorted({document for document, _ in retry.cited}))
        return replace(result, text=text, usages=usages)
    hook.alerts.hook_denied(f"Ответ в чате заменён кодом: {retry.problem() or 'пустой ответ'}")
    return replace(result, text=hook.insufficient, usages=usages)
