from collections.abc import Callable
from datetime import date

from app.agent.context import build_context, load_facts
from app.agent.entry import AgentEntry
from app.agent.loop import AgentLoop, AgentResult, Llm
from app.agent.tools import ToolContext, build_registry
from app.agent.verdict import finalize_verdict
from app.config.agent import AgentConfig
from app.journal.recorder import Journal
from app.llm.types import Message


def system_prompt(texts: dict[str, str], config: AgentConfig) -> str:
    """Системный промпт из словаря; язык ответов — из config/agent.yaml."""
    return texts["agent.system_prompt"].format(language=texts[f"agent.language.{config.language}"])


def build_agent(
    *,
    llm: Llm,
    tool_context: ToolContext,
    texts: dict[str, str],
    config: AgentConfig,
    today: Callable[[], date] = date.today,
    journal: Journal | None = None,
) -> AgentEntry:
    """Агент одной сессии: цикл, инструменты и сборщик контекста за одним входом."""
    registry = build_registry(tool_context)
    loop = AgentLoop(llm, registry, config.max_steps, texts["agent.step_limit"], journal)
    prompt = system_prompt(texts, config)

    def build_messages(history: list[Message], user_message: Message) -> list[Message]:
        # Факты читаются на каждом сообщении: сценарий и черновик могли измениться
        with tool_context.session_factory() as db:
            facts = load_facts(db, tool_context.session_id, tool_context.card)
        return build_context(prompt, texts, facts, today(), history, user_message)

    async def finalize_button(result: AgentResult) -> AgentResult:
        with tool_context.session_factory() as db:
            facts = load_facts(db, tool_context.session_id, tool_context.card)
        return await finalize_verdict(result, llm, texts, facts)

    return AgentEntry(loop, texts["agent.button_message"], build_messages, finalize_button)
