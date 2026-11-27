import re
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.adapters.result import FailureScenario
from app.agent.context import SessionFacts
from app.agent.loop import AgentResult, Llm
from app.hooks.response import ResponseHook, cited_text, observations, step_fragments

Status = Literal["green", "yellow", "red", "gray"]
# Аномалия без ссылок допустима: в руководстве нет данных (S20), модель не уверена (S14),
# код не подходит к двигателю (S19)
NO_REFERENCE_SCENARIOS = frozenset({"S14", "S19", "S20"})

# Сценарии, после которых механик повторяет запись, и сценарий лимита подписки: фронт получает
# от них только признаки, коды наружу не уходят
RETRY_RECORD_SCENARIOS = frozenset({"S30", "S40", "S41", "S42"})
SUBSCRIPTION_LIMIT_SCENARIO = FailureScenario.LIMIT_EXCEEDED.value


class InvalidVerdict(Exception):
    """Ответ модели не годится как вердикт; текст — что исправить."""


class HookViolation(InvalidVerdict):
    """Вердикт нарушил хук перед ответом: ссылки вне выдачи или числа вне процитированного."""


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
    retry_record: bool
    subscription_limit: bool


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


TEXT_BLOCKS = ("observations", "hypotheses", "checks", "repair", "limitations")


def make_verdict(
    text: str,
    new_messages: list[dict],
    texts: dict[str, str],
    facts: SessionFacts | None = None,
    hook: ResponseHook | None = None,
    fixes: list[str] | None = None,
) -> Verdict:
    """Вердикт из ответа модели и результатов цикла.

    Блок от кода берётся из решения движка этого цикла (`facts.scenario`; текст действия и ответ
    ML — из результата `run_diagnostics`), иначе из сохранённой проверки сессии. Ссылки блока
    «источник» должны быть в результатах поиска цикла, а при наличии хука числа с единицами
    в текстовых блоках — в процитированных фрагментах.

    Нарушение хука поднимает `HookViolation`. С `fixes` (после перегенерации) нарушение
    не поднимается, а исправляется: ссылки вне выдачи удаляются, нарушивший блок заменяется
    на «данных недостаточно»; что исправлено, дописывается в `fixes`.
    """
    found = observations(new_messages)
    diagnostics = next((o for o in reversed(found) if "constraints" in o), None)
    if diagnostics is not None and facts is not None and facts.scenario is not None:
        # Сценарий цикла передаёт `facts`: в результате инструмента, что видит модель, его нет
        scenario = {
            **facts.scenario.to_dict(),
            "action_text": diagnostics["constraints"].get("action_text"),
        }
        ml_status = (diagnostics.get("ml") or {}).get("status")
    elif facts is not None and facts.scenario is not None and facts.check is not None:
        scenario = {**facts.scenario.to_dict(), "action_text": None}
        ml_status = facts.check.get("status")
    else:
        raise InvalidVerdict("нет результата проверки: сначала вызвать run_diagnostics")
    blocks = parse_blocks(text)
    fragments = step_fragments(new_messages)
    seen = {(f.document, f.page) for f in fragments}
    unknown = [s for s in blocks.sources if (s.document, s.page) not in seen]
    if unknown:
        listed = ", ".join(f"{s.document}, стр. {s.page}" for s in unknown)
        if fixes is None:
            raise HookViolation(
                f"в sources есть документы и страницы вне результатов поиска: {listed}"
            )
        blocks = blocks.model_copy(
            update={"sources": [s for s in blocks.sources if (s.document, s.page) in seen]}
        )
        fixes.append(f"удалены ссылки не из выдачи: {listed}")
    if hook is not None:
        blocks = _check_numbers(blocks, fragments, texts, hook, fixes)
    if (
        ml_status == "anomaly"
        and scenario["scenario"] not in NO_REFERENCE_SCENARIOS
        and not blocks.sources
    ):
        raise HookViolation("при отклонении нужна хотя бы одна ссылка «документ, стр.» в sources")
    action = scenario.get("action_text") or texts.get(scenario["action"], scenario["action"])
    return Verdict(
        code=CodeBlock(
            status=status_color(scenario.get("urgency"), ml_status),
            action=action,
            urgency=scenario.get("urgency"),
            retry_record=scenario["scenario"] in RETRY_RECORD_SCENARIOS,
            subscription_limit=scenario["scenario"] == SUBSCRIPTION_LIMIT_SCENARIO,
        ),
        agent=blocks,
    )


def _check_numbers(
    blocks: AgentBlocks,
    fragments: list,
    texts: dict[str, str],
    hook: ResponseHook,
    fixes: list[str] | None,
) -> AgentBlocks:
    """Числа с единицами текстовых блоков должны быть в процитированных фрагментах."""
    cited = cited_text(fragments, {(s.document, s.page) for s in blocks.sources})
    bad = {
        name: missing
        for name in TEXT_BLOCKS
        if (missing := hook.units.missing(" ".join(getattr(blocks, name)), cited))
    }
    if not bad:
        return blocks
    listed = "; ".join(f"{name}: {', '.join(str(q) for q in qs)}" for name, qs in bad.items())
    if fixes is None:
        raise HookViolation(f"числа нет в процитированных фрагментах: {listed}")
    fixes.append(f"заменены блоки с числами без подтверждения: {listed}")
    return blocks.model_copy(update={name: [hook.insufficient] for name in bad})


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
    hook: ResponseHook | None = None,
) -> AgentResult:
    """Ответ цикла на кнопку становится вердиктом; невалидный ответ модель исправляет один раз.

    Нарушение хука пишет тревогу и даёт одну перегенерацию; нарушение повторяется — оно
    исправляется заменой (см. `make_verdict`). Невалидный вердикт механику не отдаётся:
    после неудачного исправления — `VerdictRejected`. Документы ссылок идут в цитаты сессии.
    """
    try:
        verdict = make_verdict(result.text, result.new_messages, texts, facts, hook)
    except InvalidVerdict as problem:
        if hook is not None and isinstance(problem, HookViolation):
            hook.alerts.hook_denied(f"Вердикт не прошёл хук: {problem}")
        repair = [
            *result.conversation,
            {"role": "user", "content": texts["agent.verdict_repair"].format(problem=problem)},
        ]
        reply = await llm.complete(repair, None)
        text = (reply.message.get("content") or "").strip()
        fixes: list[str] = []
        try:
            verdict = make_verdict(text, result.new_messages, texts, facts, hook, fixes)
        except InvalidVerdict:
            raise VerdictRejected(texts["agent.verdict_invalid"]) from None
        if fixes and hook is not None:
            hook.alerts.hook_denied("Вердикт исправлен кодом: " + "; ".join(fixes))
    if hook is not None:
        hook.cite([source.document for source in verdict.agent.sources])
    return replace(result, text=verdict.code.action, verdict=verdict.model_dump())
