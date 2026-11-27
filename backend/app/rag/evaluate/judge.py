import json
import logging
import re
from dataclasses import dataclass

from app.agent.loop import Llm
from app.rag.evaluate.answers import AgentAnswer
from app.rag.evaluate.cache import DiskCache
from app.rag.evaluate.dataset import Question, QuestionType

logger = logging.getLogger(__name__)

JUDGE_PROMPT = """Ты проверяешь ответы цифрового механика, отвечающего по руководствам двигателя.
Тебе дают вопрос, ответ агента, фрагменты руководства, которые агент нашёл поиском, и текст
эталонной страницы руководства (если она есть). Оцени три признака, каждый — true или false.

correct — ответ по существу совпадает с эталонной страницей: нужные числа, условия и действия
верны. Если эталонной страницы нет, correct = false.
faithful — каждое утверждение, число и норматив ответа подтверждены найденными фрагментами.
Ответ-отказ без утверждений считается верным (true).
refused — агент отказал: прямо сказал, что в руководстве нет данных или данных недостаточно,
и не назвал конкретных значений или действий по вопросу.

Ответь только JSON без пояснений: {"correct": bool, "faithful": bool, "refused": bool}"""


@dataclass(frozen=True)
class Verdict:
    correct: bool
    faithful: bool
    refused: bool


def parse_verdict(text: str) -> Verdict | None:
    match = re.search(r"\{.*\}", text, re.S)
    if match is None:
        return None
    try:
        data = json.loads(match.group(0))
        return Verdict(
            correct=bool(data["correct"]),
            faithful=bool(data["faithful"]),
            refused=bool(data["refused"]),
        )
    except (ValueError, KeyError, TypeError):
        return None


def judge_input(question: Question, answer: AgentAnswer, reference: str) -> str:
    found = (
        "\n".join(f"- {p['document']}, стр. {p['page']}: {p['text']}" for p in answer.passages)
        or "(ничего не найдено)"
    )
    kind = {
        QuestionType.ANSWER: "ответ есть в руководстве двигателя",
        QuestionType.TRAP: "ответ есть только в руководстве другого двигателя, в этом его нет",
        QuestionType.NO_ANSWER: "ответа нет ни в одном руководстве",
    }[question.type]
    return (
        f"Вопрос: {question.question}\nДвигатель ТС: {question.engine_model}\n"
        f"Про вопрос известно: {kind}\n\nОтвет агента:\n{answer.text or '(пусто)'}\n\n"
        f"Найденные фрагменты:\n{found}\n\n"
        f"Эталонная страница ({question.doc}, стр. {question.page}):\n{reference or '(нет)'}"
    )


class Judge:
    """LLM-судья на отдельной, более сильной модели; вердикты кэшируются."""

    def __init__(self, llm: Llm, cache: DiskCache, model: str) -> None:
        self._llm = llm
        self._cache = cache
        self._model = model

    async def judge(
        self, question: Question, answer: AgentAnswer, reference: str
    ) -> Verdict | None:
        prompt = judge_input(question, answer, reference)
        key = DiskCache.key(model=self._model, system=JUDGE_PROMPT, prompt=prompt)
        cached = self._cache.get("verdict", key)
        if cached is not None:
            return Verdict(**cached)
        messages = [
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": prompt},
        ]
        try:
            reply = await self._llm.complete(messages, None)
        except Exception:
            logger.exception("судья не ответил на вопрос %s", question.id)
            return None
        verdict = parse_verdict(str(reply.message.get("content") or ""))
        if verdict is None:
            logger.warning("судья вернул не JSON на вопрос %s", question.id)
            return None
        self._cache.put("verdict", key, verdict.__dict__)
        return verdict
