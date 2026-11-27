import logging
from dataclasses import dataclass, field
from datetime import date

from app.adapters.vehicles import VehicleCard
from app.agent.assembly import system_prompt
from app.agent.context import SessionFacts, build_context
from app.agent.loop import AgentLoop, Llm
from app.agent.manual_search import search_manual_tool
from app.agent.search import ManualSearch
from app.agent.tools import ToolContext, ToolRegistry
from app.config.agent import AgentConfig
from app.hooks.response import step_fragments
from app.rag.evaluate.cache import DiskCache
from app.rag.evaluate.dataset import Question

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentAnswer:
    """Ответ агента на вопрос набора и то, что он нашёл поиском по пути."""

    text: str
    passages: list[dict] = field(default_factory=list)  # document, page, text
    steps: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: str | None = None


def _to_json(answer: AgentAnswer) -> dict:
    return {
        "text": answer.text,
        "passages": answer.passages,
        "steps": answer.steps,
        "prompt_tokens": answer.prompt_tokens,
        "completion_tokens": answer.completion_tokens,
    }


class AnswerRunner:
    """Прогоняет вопрос через настоящий цикл агента: системный промпт, факты ТС и поиск.

    Из инструментов остаётся только поиск по руководству: вопросы набора — чат без проверки и
    заявки. Ответ кэшируется по вопросу, модели, параметрам поиска и тексту промпта.
    """

    def __init__(
        self,
        llm: Llm,
        search: ManualSearch,
        texts: dict[str, str],
        config: AgentConfig,
        cards: dict[str, VehicleCard],
        cache: DiskCache,
        *,
        model: str,
        search_params: dict[str, object],
    ) -> None:
        self._llm = llm
        self._search = search
        self._texts = texts
        self._config = config
        self._cards = cards
        self._cache = cache
        self._prompt = system_prompt(texts, config)
        self._key_parts = {"model": model, "search": search_params, "prompt": self._prompt}

    def cache_key(self, question: Question) -> str:
        return DiskCache.key(
            id=question.id,
            question=question.question,
            engine=question.engine_model,
            **self._key_parts,
        )

    async def answer(self, question: Question) -> AgentAnswer:
        key = self.cache_key(question)
        cached = self._cache.get("answer", key)
        if cached is not None:
            return AgentAnswer(**cached)
        try:
            answer = await self._ask(question)
        except Exception as error:
            logger.exception("агент не ответил на вопрос %s", question.id)
            return AgentAnswer(text="", error=f"{type(error).__name__}: {error}")
        self._cache.put("answer", key, _to_json(answer))
        return answer

    async def _ask(self, question: Question) -> AgentAnswer:
        card = self._cards[question.engine_model]
        context = ToolContext(
            session_factory=None,  # type: ignore[arg-type]
            session_id=0,
            card=card,
            adapters=None,  # type: ignore[arg-type]
            engine=None,  # type: ignore[arg-type]
            search=self._search,
            texts=self._texts,
            ticket_template=None,  # type: ignore[arg-type]
        )
        loop = AgentLoop(
            self._llm,
            ToolRegistry([search_manual_tool(self._search.documents(card.engine_model))], context),
            self._config.max_steps,
            self._texts["agent.step_limit"],
        )
        messages = build_context(
            self._prompt,
            self._texts,
            SessionFacts(card=card, documents=tuple(self._search.documents(card.engine_model))),
            date.today(),
            [],
            {"role": "user", "content": question.question},
        )
        result = await loop.run(messages)
        passages = [
            {"document": f.document, "page": f.page, "text": f.text}
            for f in step_fragments(result.new_messages)
        ]
        return AgentAnswer(
            text=result.text,
            passages=passages,
            steps=result.steps,
            prompt_tokens=sum(u.prompt_tokens for u in result.usages),
            completion_tokens=sum(u.completion_tokens for u in result.usages),
        )
