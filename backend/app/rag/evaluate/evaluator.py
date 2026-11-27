import asyncio
from pathlib import Path
from typing import Protocol

import httpx

from app.adapters.vehicles import VehicleCard
from app.agent.search import ManualSearch
from app.config.agent import AgentConfig
from app.config.manuals import ManualsConfig
from app.config.settings import Settings
from app.llm.client import LlmClient
from app.llm.factory import OPENROUTER_URL
from app.llm.openrouter import OpenRouterClient
from app.rag.evaluate.answer_metrics import AnswerOutcome
from app.rag.evaluate.answers import AnswerRunner
from app.rag.evaluate.cache import DiskCache
from app.rag.evaluate.dataset import Question
from app.rag.evaluate.judge import Judge
from app.rag.evaluate.pages import PageTexts

CONCURRENCY = 4


class AnswerEvaluator(Protocol):
    """Прогоняет вопросы через агента и судью; результат — по исходу на вопрос."""

    def evaluate(self, questions: list[Question]) -> list[AnswerOutcome]: ...


def check_llm_settings(settings: Settings) -> None:
    """Ответы агента и судья требуют ключ OpenRouter и отдельную, другую модель судьи."""
    problems = []
    if not settings.openrouter_api_key.get_secret_value():
        problems.append("OPENROUTER_API_KEY не задан")
    if not settings.judge_model:
        problems.append("JUDGE_MODEL не задан")
    elif settings.judge_model == settings.llm_model:
        problems.append("JUDGE_MODEL должен отличаться от LLM_MODEL: судья — другая модель")
    if problems:
        raise SystemExit(
            "прогон ответов агента невозможен: " + "; ".join(problems) + " (.env). "
            "Только поиск без ответов агента: флаг --retrieval-only"
        )


class LlmAnswerEvaluator:
    """Агент на модели `LLM_MODEL` и судья на `JUDGE_MODEL`; ответы и вердикты идут в кэш."""

    def __init__(
        self,
        *,
        settings: Settings,
        texts: dict[str, str],
        agent_config: AgentConfig,
        manuals: ManualsConfig,
        source_dir: Path,
        cards: dict[str, VehicleCard],
        search: ManualSearch,
        search_params: dict[str, object],
        cache: DiskCache,
        concurrency: int = CONCURRENCY,
    ) -> None:
        self._concurrency = concurrency
        self._settings = settings
        self._texts = texts
        self._agent_config = agent_config
        self._manuals = manuals
        self._source_dir = source_dir
        self._cards = cards
        self._search = search
        self._search_params = search_params
        self._cache = cache

    def evaluate(self, questions: list[Question]) -> list[AnswerOutcome]:
        return asyncio.run(self._evaluate(questions))

    async def _evaluate(self, questions: list[Question]) -> list[AnswerOutcome]:
        settings = self._settings
        unavailable = self._texts["llm.unavailable"]
        pages = PageTexts(self._manuals, self._source_dir)
        async with httpx.AsyncClient(base_url=OPENROUTER_URL) as http:
            transport = OpenRouterClient(
                http, settings.openrouter_api_key.get_secret_value(), settings.llm_timeout
            )
            agent_llm = LlmClient(
                transport, settings.llm_model, settings.llm_fallback_model, unavailable
            )
            judge_model = settings.judge_model or ""
            judge = Judge(
                LlmClient(transport, judge_model, judge_model, unavailable),
                self._cache,
                judge_model,
            )
            runner = AnswerRunner(
                agent_llm,
                self._search,
                self._texts,
                self._agent_config,
                self._cards,
                self._cache,
                model=settings.llm_model,
                search_params=self._search_params,
            )
            gate = asyncio.Semaphore(self._concurrency)

            async def one(question: Question) -> AnswerOutcome:
                async with gate:
                    answer = await runner.answer(question)
                    verdict = None
                    if answer.error is None:
                        reference = "\n\n".join(
                            f"{doc}, стр. {page}: {pages.text(doc, page)}"
                            for doc, page in question.references
                        )
                        verdict = await judge.judge(question, answer, reference)
                    return AnswerOutcome(question, answer, verdict)

            try:
                return list(await asyncio.gather(*(one(q) for q in questions)))
            finally:
                pages.close()
