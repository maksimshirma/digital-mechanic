import json
import re
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.agent.context import SessionFacts
from app.agent.loop import AgentResult, Llm

Status = Literal["green", "yellow", "red", "gray"]
# Аномалия без ссылок допустима: в руководстве нет данных (S20), модель не уверена (S14),
# код не подходит к двигателю (S19)
NO_REFERENCE_SCENARIOS = frozenset({"S14", "S19", "S20"})


class InvalidVerdict(Exception):
    """Ответ модели не годится как вердикт; текст — что исправить."""


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: str
    page: int


class AgentBlocks(BaseModel):
    """Раскрываемые блоки агента."""

    model_config = ConfigDict(extra="forbid")

    observations: list[str] = []
    hypotheses: list[str] = []
    checks: list[str] = []
    repair: list[str] = []
    sources: list[Source] = []
    limitations: list[str] = []


class CodeBlock(BaseModel):
    """Верхний блок вердикта: считает код, модель его не меняет."""

    status: Status
    action: str
    urgency: str | None
    scenario: str


class Verdict(BaseModel):
    code: CodeBlock
    agent: AgentBlocks


def status_color(urgency: str | None, ml_status: str | None) -> Status:
    """Зелёный — норма, красный — высокая срочность, жёлтый — прочие отклонения, серый — вывода нет.

    Вывода нет при сбое записи или внешнего сервиса, S14 и S19: срочности у них нет.
    """
    if ml_status == "normal":
        return "green"
    if ml_status != "anomaly" or urgency is None:
        return "gray"
    return "red" if urgency == "high" else "yellow"


def parse_blocks(text: str) -> AgentBlocks:
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return AgentBlocks.model_validate_json(body)
    except ValidationError as error:
        fields = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        raise InvalidVerdict(f"ответ не по схеме блоков ({fields})") from None


def _observations(messages: list[dict]) -> list[dict]:
    """Результаты инструментов цикла как словари; предупреждение о повторе снимается."""
    found = []
    for message in messages:
        if message.get("role") != "tool":
            continue
        try:
            data = json.loads(message["content"])
        except ValueError:
            continue
        if isinstance(data, dict):
            found.append(data.get("result", data) if "warning" in data else data)
    return found


def make_verdict(
    text: str,
    new_messages: list[dict],
    texts: dict[str, str],
    facts: SessionFacts | None = None,
) -> Verdict:
    """Вердикт из ответа модели и результатов цикла.

    Блок от кода берётся из результата `run_diagnostics` этого цикла, иначе из сохранённой
    проверки сессии. Ссылки блока «источник» должны быть в результатах поиска цикла.
    """
    observations = _observations(new_messages)
    diagnostics = next((o for o in reversed(observations) if "scenario" in o), None)
    if diagnostics is not None:
        scenario = diagnostics["scenario"]
        ml_status = (diagnostics.get("ml") or {}).get("status")
    elif facts is not None and facts.scenario is not None and facts.check is not None:
        scenario = {**facts.scenario.to_dict(), "action_text": None}
        ml_status = facts.check.get("status")
    else:
        raise InvalidVerdict("нет результата проверки: сначала вызвать run_diagnostics")
    blocks = parse_blocks(text)
    seen = {(p["document"], p["page"]) for o in observations for p in o.get("passages", [])}
    unknown = [s for s in blocks.sources if (s.document, s.page) not in seen]
    if unknown:
        raise InvalidVerdict(
            f"в sources есть документы и страницы вне результатов поиска: "
            f"{', '.join(f'{s.document}, стр. {s.page}' for s in unknown)}"
        )
    if (
        ml_status == "anomaly"
        and scenario["scenario"] not in NO_REFERENCE_SCENARIOS
        and not blocks.sources
    ):
        raise InvalidVerdict("при отклонении нужна хотя бы одна ссылка «документ, стр.» в sources")
    action = scenario.get("action_text") or texts.get(scenario["action"], scenario["action"])
    return Verdict(
        code=CodeBlock(
            status=status_color(scenario.get("urgency"), ml_status),
            action=action,
            urgency=scenario.get("urgency"),
            scenario=scenario["scenario"],
        ),
        agent=blocks,
    )


class VerdictRejected(Exception):
    """Вердикт не получился даже после исправления; `message` — текст механику."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


async def finalize_verdict(
    result: AgentResult,
    llm: Llm,
    texts: dict[str, str],
    facts: SessionFacts | None = None,
) -> AgentResult:
    """Ответ цикла на кнопку становится вердиктом; невалидный ответ модель исправляет один раз.

    Невалидный вердикт механику не отдаётся: после неудачного исправления — `VerdictRejected`.
    """
    try:
        verdict = make_verdict(result.text, result.new_messages, texts, facts)
    except InvalidVerdict as problem:
        repair = [
            *result.conversation,
            {"role": "user", "content": texts["agent.verdict_repair"].format(problem=problem)},
        ]
        reply = await llm.complete(repair, None)
        text = (reply.message.get("content") or "").strip()
        try:
            verdict = make_verdict(text, result.new_messages, texts, facts)
        except InvalidVerdict:
            raise VerdictRejected(texts["agent.verdict_invalid"]) from None
    return replace(result, text=verdict.code.action, verdict=verdict.model_dump())
