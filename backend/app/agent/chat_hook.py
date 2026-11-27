from dataclasses import replace

from app.agent.loop import AgentResult, Llm
from app.agent.plain import clean_codes
from app.hooks.response import ResponseHook, check_chat_answer, step_fragments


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
    check = check_chat_answer(result.text, fragments, hook.units)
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
    retry = check_chat_answer(text, fragments, hook.units)
    usages = [*result.usages, reply.usage]
    if retry.ok and text:
        hook.cite(sorted({document for document, _ in retry.cited}))
        return replace(result, text=text, usages=usages)
    hook.alerts.hook_denied(f"Ответ в чате заменён кодом: {retry.problem() or 'пустой ответ'}")
    return replace(result, text=hook.insufficient, usages=usages)
