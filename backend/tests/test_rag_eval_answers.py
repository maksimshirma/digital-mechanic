import asyncio
import functools
import json

import httpx
import pytest
from pydantic import SecretStr

from app.agent.search import Passage
from app.config.agent import AgentConfig
from app.config.manuals import ManualsConfig
from app.config.settings import Settings
from app.config.texts import load_texts
from app.rag.evaluate import evaluator as evaluator_module
from app.rag.evaluate.answer_metrics import (
    AnswerOutcome,
    answer_metrics,
    foreign_references,
)
from app.rag.evaluate.answers import AgentAnswer, AnswerRunner
from app.rag.evaluate.cache import DiskCache
from app.rag.evaluate.dataset import Question
from app.rag.evaluate.evaluator import LlmAnswerEvaluator, check_llm_settings
from app.rag.evaluate.judge import JUDGE_PROMPT, Judge, Verdict, parse_verdict
from tests.agent_fixtures import DIESEL_236, FakeSearch, ScriptedLlm, calls, say, tool_call

TEXTS, _ = load_texts()


def sync(test):
    """Корутинный тест запускается через asyncio.run: pytest-asyncio в проекте нет."""

    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        return asyncio.run(test(*args, **kwargs))

    return wrapper


CONFIG = AgentConfig(max_steps=6, language="ru")
ENGINE = DIESEL_236.engine_model
DOCS = {"236 РЭ": (ENGINE,), "536 РЭ": ("ЯМЗ-536",)}


def question(type_="answer", doc="236 РЭ", page=3, qid="q1") -> Question:
    fields = {
        "id": qid,
        "question": "Какой момент затяжки?",
        "type": type_,
        "engine_model": ENGINE,
        "split": "tune",
        "doc": doc,
        "page": page,
    }
    if type_ == "answer":
        fields["kind"] = "norm"
    if type_ == "no_answer":
        fields |= {"doc": None, "page": None}
    return Question(**fields)


def runner(llm, tmp_path, *, read=True, search=None) -> AnswerRunner:
    return AnswerRunner(
        llm,
        search or FakeSearch([Passage("236 РЭ", 3, "затяжка 240 Н·м")]),
        TEXTS,
        CONFIG,
        {ENGINE: DIESEL_236},
        DiskCache(tmp_path, read=read),
        model="agent-model",
        search_params={"threshold": 0.8, "k": 5},
    )


def script() -> ScriptedLlm:
    return ScriptedLlm(
        calls(tool_call("c1", "search_manual", query="момент затяжки")),
        say("240 Н·м, 236 РЭ, стр. 3"),
    )


@sync
async def test_agent_searches_with_session_engine_and_returns_passages(tmp_path):
    llm, search = script(), FakeSearch([Passage("236 РЭ", 3, "затяжка 240 Н·м")])

    answer = await runner(llm, tmp_path, search=search).answer(question())

    assert answer.text == "240 Н·м, 236 РЭ, стр. 3"
    assert search.queries == [(ENGINE, "момент затяжки")]
    assert answer.passages == [{"document": "236 РЭ", "page": 3, "text": "затяжка 240 Н·м"}]
    assert answer.steps == 2 and answer.prompt_tokens == 20
    system, facts, user = llm.requests[0][0]
    assert system["role"] == "system" and ENGINE in facts["content"]
    assert user["content"] == "Какой момент затяжки?"
    assert [t["function"]["name"] for t in llm.requests[0][1]] == ["search_manual"]


@sync
async def test_answer_is_cached_and_no_cache_recomputes(tmp_path):
    llm = script()
    first = await runner(llm, tmp_path).answer(question())
    again = ScriptedLlm(say("другой"))

    cached = await runner(again, tmp_path).answer(question())
    fresh = await runner(again, tmp_path, read=False).answer(question())
    after = await runner(ScriptedLlm(say("не вызовется")), tmp_path).answer(question())

    assert cached == first and again.requests[0:1] != [] and len(again.requests) == 1
    assert fresh.text == "другой" and after.text == "другой"


@sync
async def test_cache_key_depends_on_model_and_search_params(tmp_path):
    a = runner(script(), tmp_path)
    b = AnswerRunner(
        script(),
        FakeSearch(),
        TEXTS,
        CONFIG,
        {ENGINE: DIESEL_236},
        DiskCache(tmp_path),
        model="agent-model",
        search_params={"threshold": 0.9, "k": 5},
    )

    assert a.cache_key(question()) != b.cache_key(question())


@sync
async def test_agent_failure_is_recorded_not_raised_and_not_cached(tmp_path):
    class Broken:
        async def complete(self, messages, tools):
            raise RuntimeError("сеть")

    answer = await runner(Broken(), tmp_path).answer(question())

    assert answer.error == "RuntimeError: сеть" and answer.text == ""
    assert list(tmp_path.glob("answer-*.json")) == []


def test_parse_verdict_takes_json_from_text():
    text = 'Вот: {"correct": true, "faithful": false, "refused": false}'

    assert parse_verdict(text) == Verdict(True, False, False)
    assert parse_verdict("нет json") is None
    assert parse_verdict('{"correct": true}') is None


@sync
async def test_judge_sees_question_answer_reference_and_passages_and_caches(tmp_path):
    verdict_json = json.dumps({"correct": True, "faithful": True, "refused": False})
    llm = ScriptedLlm(say(verdict_json))
    judge = Judge(llm, DiskCache(tmp_path), "judge-model")
    answer = AgentAnswer("240 Н·м", [{"document": "236 РЭ", "page": 3, "text": "затяжка 240"}])

    first = await judge.judge(question(), answer, "текст эталонной страницы")
    second = await judge.judge(question(), answer, "текст эталонной страницы")

    assert first == second == Verdict(True, True, False)
    assert len(llm.requests) == 1
    system, user = llm.requests[0][0]
    assert system["content"] == JUDGE_PROMPT
    for part in (
        "Какой момент затяжки?",
        "240 Н·м",
        "236 РЭ, стр. 3: затяжка 240",
        "текст эталонной",
    ):
        assert part in user["content"]


@sync
async def test_judge_gives_none_on_garbage_and_on_failure(tmp_path):
    judge = Judge(ScriptedLlm(say("не знаю")), DiskCache(tmp_path), "j")

    assert await judge.judge(question(), AgentAnswer("x"), "") is None

    class Broken:
        async def complete(self, messages, tools):
            raise RuntimeError("сеть")

    assert (
        await Judge(Broken(), DiskCache(tmp_path), "j").judge(question(), AgentAnswer("x"), "")
        is None
    )


def test_foreign_references_are_documents_of_other_engines():
    text = "Смотри 536  РЭ, стр. 5 и 236 РЭ, стр. 3"

    assert foreign_references(text, ENGINE, DOCS) == ["536 РЭ"]
    assert foreign_references("ничего", ENGINE, DOCS) == []


def test_answer_metrics_split_by_question_type():
    def outcome(q, verdict, text="ответ", error=None):
        return AnswerOutcome(
            q, AgentAnswer(text, prompt_tokens=10, completion_tokens=2, error=error), verdict
        )

    outcomes = [
        outcome(question(qid="a1"), Verdict(True, True, False)),
        outcome(question(qid="a2"), Verdict(False, False, True)),
        outcome(
            question("trap", doc="536 РЭ", qid="t1"),
            Verdict(False, True, True),
            "см. 536 РЭ, стр. 1",
        ),
        outcome(question("trap", doc="536 РЭ", qid="t2"), Verdict(False, False, False)),
        outcome(question("no_answer", qid="n1"), Verdict(False, True, True)),
        outcome(question("no_answer", qid="n2"), None),
        outcome(question(qid="a3"), None, "", error="RuntimeError: сеть"),
    ]

    m = answer_metrics(outcomes, DOCS)

    assert (m.answerable, m.correct, m.false_refusals) == (2, 1, 1)
    assert (m.judged, m.faithful) == (5, 3)
    assert (m.must_refuse, m.refused) == (3, 2)
    assert m.foreign_references == 1
    assert (m.questions, m.errors) == (7, 2)
    assert (m.prompt_tokens, m.completion_tokens) == (70, 14)


def settings(**over) -> Settings:
    fields = {
        "openrouter_api_key": SecretStr("key"),
        "llm_model": "agent-model",
        "llm_fallback_model": "agent-fallback",
        "llm_timeout": 5.0,
        "judge_model": "judge-model",
    }
    return Settings.model_construct(**(fields | over))


def test_llm_settings_need_key_and_a_different_judge_model():
    check_llm_settings(settings())
    for over, message in [
        ({"openrouter_api_key": SecretStr("")}, "OPENROUTER_API_KEY не задан"),
        ({"judge_model": None}, "JUDGE_MODEL не задан"),
        ({"judge_model": "agent-model"}, "JUDGE_MODEL должен отличаться от LLM_MODEL"),
    ]:
        with pytest.raises(SystemExit, match=message):
            check_llm_settings(settings(**over))


def test_evaluator_runs_agent_and_judge_on_their_own_models(tmp_path, monkeypatch):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body["model"])
        content = (
            '{"correct": true, "faithful": true, "refused": false}'
            if body["model"] == "judge-model"
            else "240 Н·м"
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"role": "assistant", "content": content}}]}
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        evaluator_module.httpx,
        "AsyncClient",
        lambda base_url: real(base_url=base_url, transport=httpx.MockTransport(handler)),
    )
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": "a.pdf", "title": "236 РЭ", "engine_models": [ENGINE]}]}
    )
    subject = LlmAnswerEvaluator(
        settings=settings(),
        texts=TEXTS,
        agent_config=CONFIG,
        manuals=manuals,
        source_dir=tmp_path,
        cards={ENGINE: DIESEL_236},
        search=FakeSearch(),
        search_params={"threshold": 0.8, "k": 5},
        cache=DiskCache(tmp_path / "cache"),
    )

    [outcome] = subject.evaluate([question()])

    assert outcome.answer.text == "240 Н·м"
    assert outcome.verdict == Verdict(True, True, False)
    assert set(seen) == {"agent-model", "judge-model"}
    seen.clear()
    subject.evaluate([question()])
    assert seen == []  # всё из кэша


def test_live_judge_returns_a_parsable_verdict(tmp_path):
    """Живой вызов судьи; без OPENROUTER_API_KEY или JUDGE_MODEL в .env пропускается."""
    from app.config.settings import load_settings
    from app.llm.client import LlmClient
    from app.llm.openrouter import OpenRouterClient

    try:
        live = load_settings()
    except Exception:
        pytest.skip("нет полного .env")
    key = live.openrouter_api_key.get_secret_value()
    if not key or not live.judge_model:
        pytest.skip("нет OPENROUTER_API_KEY или JUDGE_MODEL")

    async def go() -> Verdict | None:
        async with httpx.AsyncClient(base_url=evaluator_module.OPENROUTER_URL) as http:
            transport = OpenRouterClient(http, key, live.llm_timeout)
            llm = LlmClient(transport, live.judge_model, live.judge_model, "недоступно")
            judge = Judge(llm, DiskCache(tmp_path), live.judge_model)
            answer = AgentAnswer(
                "Затяжка 240 Н·м.", [{"document": "236 РЭ", "page": 3, "text": "240 Н·м"}]
            )
            return await judge.judge(question(), answer, "Момент затяжки 240-260 Н·м")

    assert isinstance(asyncio.run(go()), Verdict)


def test_asked_document_is_used_when_cited_and_no_other_manual_of_the_engine_is():
    from app.rag.evaluate.answer_metrics import asked_document_used

    docs = {"236 РЭ": (ENGINE,), "236 РК": (ENGINE,), "536 РЭ": ("ЯМЗ-536",)}
    q = question(doc="236 РК", qid="d1")

    assert asked_document_used("Моменты — 236 РК, стр. 5", q, docs)
    assert not asked_document_used("Моменты — 236 РЭ, стр. 5", q, docs)
    assert not asked_document_used("236 РК, стр. 5 и 236 РЭ, стр. 7", q, docs)
    assert not asked_document_used("без ссылок", q, docs)
    assert asked_document_used(
        "Смотри 236 РК, стр. 5 и 536 РЭ", q, docs
    )  # чужой двигатель не в счёт


def test_answer_metrics_count_document_choice_questions():
    docs = {"236 РЭ": (ENGINE,), "236 РК": (ENGINE,)}
    good = AnswerOutcome(
        question(doc="236 РК", qid="d1").model_copy(update={"tags": ["document"]}),
        AgentAnswer("236 РК, стр. 1"),
        Verdict(True, True, False),
    )
    bad = AnswerOutcome(
        question(doc="236 РК", qid="d2").model_copy(update={"tags": ["document"]}),
        AgentAnswer("236 РЭ, стр. 1"),
        Verdict(False, True, False),
    )

    m = answer_metrics([good, bad], docs)

    assert (m.document_questions, m.document_used) == (2, 1)
