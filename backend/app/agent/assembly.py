from collections.abc import Callable
from dataclasses import replace
from datetime import date

from app.agent.chat_hook import clean_chat, ensure_search, finalize_chat
from app.agent.context import build_context, load_facts
from app.agent.draft_request import ensure_draft
from app.agent.entry import AgentEntry
from app.agent.journaled_llm import JournaledLlm
from app.agent.loop import AgentLoop, AgentResult, Llm
from app.agent.quantities import UnitTable
from app.agent.tools import ToolContext, build_registry
from app.agent.verdict import finalize_verdict
from app.config.agent import AgentConfig
from app.config.plain_language import PlainLanguageConfig
from app.db.citations import record_citations
from app.hooks.alerts import HookAlerts, LoggedAlerts
from app.hooks.response import ResponseHook
from app.journal.recorder import Journal
from app.llm.types import Message


def system_prompt(
    texts: dict[str, str], config: AgentConfig, plain: PlainLanguageConfig | None = None
) -> str:
    """Системный промпт из словаря; язык ответов — из config/agent.yaml.

    С `plain` в конец добавляется правило простого языка с терминами и пределами длины.
    """
    prompt = texts["agent.system_prompt"].format(
        language=texts[f"agent.language.{config.language}"]
    )
    if plain is None:
        return prompt
    rule = texts["agent.plain_language"].format(
        terms=plain.prompt_text(),
        max_items=plain.max_items,
        max_item_length=plain.max_item_length,
    )
    return f"{prompt}\n{rule}"


def build_agent(
    *,
    llm: Llm,
    tool_context: ToolContext,
    texts: dict[str, str],
    config: AgentConfig,
    today: Callable[[], date] = date.today,
    journal: Journal | None = None,
    units: UnitTable | None = None,
    alerts: HookAlerts | None = None,
    plain: PlainLanguageConfig | None = None,
) -> AgentEntry:
    """Агент одной сессии: цикл, инструменты и сборщик контекста за одним входом.

    С `units` включается хук перед ответом: ссылки и числа вердикта и ответов в чате.
    """
    registry = build_registry(tool_context)
    # Вызовы LLM после цикла (дозапрос черновика, перегенерации) тоже идут в журнал
    after = JournaledLlm(llm, journal) if journal is not None else llm
    loop = AgentLoop(llm, registry, config.max_steps, texts["agent.step_limit"], journal)
    prompt = system_prompt(texts, config, plain)
    hook = (
        ResponseHook(
            units, alerts or LoggedAlerts(), _citer(tool_context), texts["hook.insufficient"]
        )
        if units is not None
        else None
    )

    def build_messages(history: list[Message], user_message: Message) -> list[Message]:
        # Факты читаются на каждом сообщении: сценарий и черновик могли измениться
        with tool_context.session_factory() as db:
            facts = load_facts(db, tool_context.session_id, tool_context.card)
        return build_context(prompt, texts, with_documents(facts), today(), history, user_message)

    def with_documents(facts):
        titles = tool_context.search.documents(tool_context.card.engine_model)
        return replace(facts, documents=tuple(titles))

    async def finalize_button(result: AgentResult) -> AgentResult:
        with tool_context.session_factory() as db:
            facts = load_facts(db, tool_context.session_id, tool_context.card)
        if tool_context.decisions:
            # Сбой внешней системы в проверку не сохраняется, поэтому сценарий цикла берём у движка
            facts = replace(facts, scenario=tool_context.decisions[-1])
        result = await finalize_verdict(result, after, texts, facts, hook, plain)
        return await ensure_draft(result, after, registry, tool_context, texts)

    async def finalize_answer(result: AgentResult) -> AgentResult:
        result = await ensure_search(result, after, registry, texts)
        result = (
            await finalize_chat(result, after, texts, hook) if hook else clean_chat(result, texts)
        )
        figures = [
            {"id": f.id, "caption": f.caption, "document": f.document, "page": f.page}
            for f in tool_context.figures
        ]
        return replace(result, figures=figures) if figures else result

    return AgentEntry(
        loop, texts["agent.button_message"], build_messages, finalize_button, finalize_answer
    )


def _citer(context: ToolContext) -> Callable[[list[str]], None]:
    def cite(titles: list[str]) -> None:
        with context.session_factory() as db:
            record_citations(db, context.session_id, titles)

    return cite
