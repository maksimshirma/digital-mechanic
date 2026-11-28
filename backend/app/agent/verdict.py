import re
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.adapters.result import FailureScenario
from app.agent.context import SessionFacts
from app.agent.kind import Kind, verdict_kind
from app.agent.loop import AgentResult, Llm
from app.agent.plain import clean_blocks, clean_codes, fit_limits, over_limits
from app.config.plain_language import PlainLanguageConfig
from app.hooks.response import ResponseHook, cited_text, observations, step_fragments

Status = Literal["green", "yellow", "red", "gray"]

# Сценарии, после которых механик повторяет запись, и сценарий лимита подписки: фронт получает
# от них только признаки, коды наружу не уходят
RETRY_RECORD_SCENARIOS = frozenset({"S30", "S40", "S41", "S42"})
SUBSCRIPTION_LIMIT_SCENARIO = FailureScenario.LIMIT_EXCEEDED.value
# Ступень уверенности «низкая» даёт базовый сценарий S14
LOW_CONFIDENCE_BASE = "S14"


class InvalidVerdict(Exception):
    """Ответ модели не годится как вердикт; текст — что исправить."""


class HookViolation(InvalidVerdict):
    """Вердикт нарушил хук перед ответом: ссылки вне выдачи или числа вне процитированного."""


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: str
    page: int


class NormalBlocks(BaseModel):
    """Поля нормы."""

    model_config = ConfigDict(extra="forbid")

    recommendations: list[str] = []
    limitations: list[str] = []
    sources: list[Source] = []


class AnomalyBlocks(BaseModel):
    """Поля отклонения."""

    model_config = ConfigDict(extra="forbid")

    signs: list[str] = []
    causes: list[str] = []
    risks: list[str] = []
    usage: list[str] = []
    repair: list[str] = []
    limitations: list[str] = []
    sources: list[Source] = []


class InsufficientBlocks(BaseModel):
    """Поля вердикта «данных недостаточно»; рекомендация дефектовки — от интерфейса."""

    model_config = ConfigDict(extra="forbid")

    limitations: list[str] = []


class FailedBlocks(BaseModel):
    """У сбоя проверки полей нет: заключение не формируется."""

    model_config = ConfigDict(extra="forbid")


Blocks = NormalBlocks | AnomalyBlocks | InsufficientBlocks | FailedBlocks

BLOCKS: dict[Kind, type[BaseModel]] = {
    "normal": NormalBlocks,
    "anomaly": AnomalyBlocks,
    "insufficient": InsufficientBlocks,
    "failed": FailedBlocks,
}


class CodeBlock(BaseModel):
    """Верхний блок вердикта: считает код, модель его не меняет."""

    kind: Kind
    status: Status
    headline: str
    title: str | None
    # Наблюдаемые признаки из ответа ML: у «данных недостаточно», когда ML назвал неисправность
    description: str | None = None
    confidence: int | None
    low_confidence: bool
    urgency: str | None
    retry_record: bool
    subscription_limit: bool


class Verdict(BaseModel):
    code: CodeBlock
    agent: Blocks


def status_color(kind: Kind, urgency: str | None) -> Status:
    """Зелёный — норма, красный — отклонение высокой срочности, жёлтый — прочие отклонения,
    серый — вывода нет (данных недостаточно или сбой проверки)."""
    if kind == "normal":
        return "green"
    if kind == "anomaly":
        return "red" if urgency == "high" else "yellow"
    return "gray"


def parse_blocks(text: str, kind: Kind) -> Blocks:
    """Поля агента по схеме вида. У сбоя проверки полей нет: ответ модели не читается."""
    schema = BLOCKS[kind]
    if kind == "failed":
        return FailedBlocks()
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return schema.model_validate_json(body)
    except ValidationError as error:
        fields = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        raise InvalidVerdict(f"ответ не по схеме полей вида {kind} ({fields})") from None


def text_fields(blocks: BaseModel) -> list[str]:
    """Имена полей-списков строк, кроме ссылок."""
    return [name for name in type(blocks).model_fields if name != "sources"]


def fill_empty(blocks: Blocks, no_data: str) -> Blocks:
    """Пустое поле — «данных недостаточно»: структура вердикта всегда полная."""
    empty = {name: [no_data] for name in text_fields(blocks) if not getattr(blocks, name)}
    return blocks.model_copy(update=empty) if empty else blocks


def make_verdict(
    text: str,
    new_messages: list[dict],
    texts: dict[str, str],
    facts: SessionFacts | None = None,
    hook: ResponseHook | None = None,
    fixes: list[str] | None = None,
    plain: PlainLanguageConfig | None = None,
) -> Verdict:
    """Вердикт из ответа модели и результатов цикла.

    Вид, цвет, срочность, уверенность и название берутся из решения движка этого цикла
    (`facts.scenario`; ответ ML — из результата `run_diagnostics`), иначе из сохранённой
    проверки сессии. Ссылки полей должны быть в результатах поиска цикла, а при наличии хука
    числа с единицами в текстовых полях — в процитированных фрагментах.

    Нарушение хука поднимает `HookViolation`. С `fixes` (после перегенерации) нарушение
    не поднимается, а исправляется: ссылки вне выдачи удаляются, нарушившее поле заменяется
    на «данных недостаточно», отклонение без ссылок становится «данных недостаточно»;
    что исправлено, дописывается в `fixes`.

    Коды `S..` и `F..` из текстов вырезает код сам. С `plain` превышение пределов длины —
    ответ не по схеме; с `fixes` лишнее отбрасывается.
    """
    found = observations(new_messages)
    diagnostics = next((o for o in reversed(found) if "constraints" in o), None)
    if diagnostics is not None and facts is not None and facts.scenario is not None:
        # Сценарий цикла передаёт `facts`: в результате инструмента, что видит модель, его нет
        scenario = {
            **facts.scenario.to_dict(),
            "action_text": diagnostics["constraints"].get("action_text"),
        }
        ml = diagnostics.get("ml") or {}
    elif facts is not None and facts.scenario is not None and facts.check is not None:
        scenario = {**facts.scenario.to_dict(), "action_text": None}
        ml = facts.check
    else:
        raise InvalidVerdict("нет результата проверки: сначала вызвать run_diagnostics")
    kind = verdict_kind(scenario["scenario"], ml.get("status"))
    no_data = texts["verdict.no_data"]
    blocks = parse_blocks(text, kind)
    names = text_fields(blocks)
    blocks = clean_blocks(blocks, names, texts)
    if plain is not None and (long := over_limits(blocks, names, plain)):
        if fixes is None:
            raise InvalidVerdict(
                f"слишком длинные поля: {', '.join(long)}; "
                f"не больше {plain.max_items} пунктов по {plain.max_item_length} символов"
            )
        blocks = fit_limits(blocks, long, plain)
        fixes.append(f"сокращены поля: {', '.join(long)}")
    fragments = step_fragments(new_messages)
    if hasattr(blocks, "sources"):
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
        if kind == "anomaly" and not blocks.sources:
            if fixes is None:
                raise HookViolation(
                    "при отклонении нужна хотя бы одна ссылка «документ, стр.» в sources"
                )
            fixes.append("отклонение без ссылок выдано как «данных недостаточно»")
            kind = "insufficient"
            blocks = InsufficientBlocks(limitations=blocks.limitations)
    if hook is not None:
        blocks = _check_numbers(blocks, fragments, hook, fixes)
    blocks = fill_empty(blocks, no_data)
    return Verdict(
        code=_code_block(kind, scenario, ml, texts),
        agent=blocks,
    )


def _code_block(kind: Kind, scenario: dict, ml: dict, texts: dict[str, str]) -> CodeBlock:
    title = description = None
    # «Данных недостаточно» при названной ML неисправности: вид и признаки показываются,
    # но вывода по ним нет
    named = kind == "anomaly" or (kind == "insufficient" and ml.get("anomaly_type"))
    if named:
        title = ml.get("anomaly_title") or texts.get(f"fault.{ml.get('anomaly_type')}")
    if kind == "insufficient" and named and isinstance(ml.get("description"), str):
        description = clean_codes(ml["description"], texts) or None
    # У сбоя проверки заключения нет, а с ним и уверенности
    confidence = ml.get("confidence") if kind != "failed" else None
    title = clean_codes(title, texts) if title else None
    headline = texts[f"verdict.headline.{kind}{_headline_suffix(kind, title)}"]
    return CodeBlock(
        kind=kind,
        status=status_color(kind, scenario.get("urgency")),
        headline=headline.format(title=title) if title else headline,
        title=title,
        description=description,
        confidence=round(confidence * 100) if isinstance(confidence, int | float) else None,
        low_confidence=scenario["base"] == LOW_CONFIDENCE_BASE and kind != "failed",
        urgency=scenario.get("urgency") if kind == "anomaly" else None,
        retry_record=scenario["scenario"] in RETRY_RECORD_SCENARIOS,
        subscription_limit=scenario["scenario"] == SUBSCRIPTION_LIMIT_SCENARIO,
    )


def _headline_suffix(kind: Kind, title: str | None) -> str:
    if kind == "anomaly" and not title:
        return "_untitled"
    if kind == "insufficient" and title:
        return "_titled"
    return ""


def _check_numbers(
    blocks: Blocks,
    fragments: list,
    hook: ResponseHook,
    fixes: list[str] | None,
) -> Blocks:
    """Числа с единицами текстовых полей должны быть в процитированных фрагментах."""
    sources = getattr(blocks, "sources", [])
    cited = cited_text(fragments, {(s.document, s.page) for s in sources})
    bad = {
        name: missing
        for name in text_fields(blocks)
        if (missing := hook.units.missing(" ".join(getattr(blocks, name)), cited))
    }
    if not bad:
        return blocks
    listed = "; ".join(f"{name}: {', '.join(str(q) for q in qs)}" for name, qs in bad.items())
    if fixes is None:
        raise HookViolation(f"числа нет в процитированных фрагментах: {listed}")
    fixes.append(f"заменены поля с числами без подтверждения: {listed}")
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
    plain: PlainLanguageConfig | None = None,
) -> AgentResult:
    """Ответ цикла на кнопку становится вердиктом; невалидный ответ модель исправляет один раз.

    Нарушение хука пишет тревогу и даёт одну перегенерацию; нарушение повторяется — оно
    исправляется заменой (см. `make_verdict`). Невалидный вердикт механику не отдаётся:
    после неудачного исправления — `VerdictRejected`. Документы ссылок идут в цитаты сессии.
    """
    try:
        verdict = make_verdict(result.text, result.new_messages, texts, facts, hook, plain=plain)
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
            verdict = make_verdict(text, result.new_messages, texts, facts, hook, fixes, plain)
        except InvalidVerdict:
            raise VerdictRejected(texts["agent.verdict_invalid"]) from None
        if fixes and hook is not None:
            hook.alerts.hook_denied("Вердикт исправлен кодом: " + "; ".join(fixes))
    if hook is not None:
        hook.cite([source.document for source in getattr(verdict.agent, "sources", [])])
    return replace(result, text=verdict.code.headline, verdict=verdict.model_dump())
