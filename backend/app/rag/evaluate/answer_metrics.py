import re
from collections.abc import Mapping
from dataclasses import dataclass

from app.rag.evaluate.answers import AgentAnswer
from app.rag.evaluate.dataset import Question, QuestionType
from app.rag.evaluate.judge import Verdict


@dataclass(frozen=True)
class AnswerOutcome:
    """Ответ агента на вопрос набора и вердикт судьи (`None` — судья не ответил)."""

    question: Question
    answer: AgentAnswer
    verdict: Verdict | None


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).casefold()


def foreign_references(
    answer_text: str, engine_model: str, documents: Mapping[str, tuple[str, ...]]
) -> list[str]:
    """Названия руководств другого двигателя, на которые ссылается ответ."""
    text = _normalize(answer_text)
    return [
        title
        for title, engines in documents.items()
        if engine_model not in engines and _normalize(title) in text
    ]


@dataclass(frozen=True)
class AnswerMetrics:
    """Метрики ответа: correctness, faithfulness, refusal, ложные отказы, ссылки на чужое."""

    questions: int
    errors: int  # агент или судья не ответили: в метриках не участвуют
    answerable: int
    correct: int
    judged: int
    faithful: int
    must_refuse: int  # ловушки и вопросы без ответа
    refused: int
    false_refusals: int  # отказ на вопросе, ответ на который в руководстве есть
    foreign_references: int
    prompt_tokens: int
    completion_tokens: int


def answer_metrics(
    outcomes: list[AnswerOutcome], documents: Mapping[str, tuple[str, ...]]
) -> AnswerMetrics:
    judged = [o for o in outcomes if o.verdict is not None and o.answer.error is None]
    answerable = [o for o in judged if o.question.type == QuestionType.ANSWER]
    must_refuse = [o for o in judged if o.question.type != QuestionType.ANSWER]
    return AnswerMetrics(
        questions=len(outcomes),
        errors=len(outcomes) - len(judged),
        answerable=len(answerable),
        correct=sum(o.verdict.correct for o in answerable),
        judged=len(judged),
        faithful=sum(o.verdict.faithful for o in judged),
        must_refuse=len(must_refuse),
        refused=sum(o.verdict.refused for o in must_refuse),
        false_refusals=sum(o.verdict.refused for o in answerable),
        foreign_references=sum(
            len(foreign_references(o.answer.text, o.question.engine_model, documents))
            for o in outcomes
            if o.answer.error is None
        ),
        prompt_tokens=sum(o.answer.prompt_tokens for o in outcomes),
        completion_tokens=sum(o.answer.completion_tokens for o in outcomes),
    )
