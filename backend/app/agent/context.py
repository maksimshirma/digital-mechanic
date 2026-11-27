import json
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.adapters.vehicles import VehicleCard
from app.agent.kind import verdict_kind
from app.db.checks import last_valid_check, stored_result
from app.db.models import DiagnosticSession
from app.db.tickets import get_draft
from app.llm.types import Message
from app.rules.result import ScenarioResult

HISTORY_LIMIT = 10
SEARCH_TOOL = "search_manual"
FACTS_MARK = "[Факты сессии]"
ML_FIELDS = (
    "status",
    "anomaly_type",
    "anomaly_title",
    "anomaly_score",
    "confidence",
    "signal_quality",
    "description",
)


@dataclass(frozen=True)
class SessionFacts:
    """Факты, на которых строятся ответы: ТС, последняя валидная проверка, сценарий, черновик."""

    card: VehicleCard
    check: dict | None = None
    scenario: ScenarioResult | None = None
    draft: dict | None = None
    documents: tuple[str, ...] = ()  # руководства двигателя ТС: значения аргумента document


def load_facts(db: Session, session_id: int, card: VehicleCard) -> SessionFacts:
    session = db.get(DiagnosticSession, session_id)
    check = last_valid_check(db, session)
    draft = get_draft(db, session)
    return SessionFacts(
        card=card,
        check=check.ml_response if check else None,
        scenario=stored_result(check) if check else None,
        draft=draft.fields if draft else None,
    )


def reference_text(texts: dict[str, str]) -> str:
    """Справочник кодов неисправностей. Не зависит от сессии, префикс стабилен."""
    faults = sorted(key for key in texts if key.startswith("fault."))
    lines = ["Справочник кодов неисправностей:"]
    lines += [f"- {key.split('.')[1]}: {texts[key]}" for key in faults]
    return "\n".join(lines)


def constraints_of(
    result: ScenarioResult, texts: dict[str, str], ml_status: str | None = None
) -> dict:
    """Ограничения проверки для модели: вид вердикта, действие, режим заявки, срочность.

    Без кода сценария.
    """
    return {
        "kind": verdict_kind(result.scenario, ml_status),
        "action_text": texts.get(result.action, result.action),
        "ticket": result.ticket,
        "urgency": result.urgency,
    }


def facts_text(facts: SessionFacts, today: date, texts: dict[str, str]) -> str:
    card = facts.card
    lines = [
        FACTS_MARK,
        f"Дата: {today.isoformat()}",
        f"ТС: {card.vehicle_id}, {card.make} {card.model or ''}".rstrip()
        + f", {card.vehicle_type}, двигатель {card.engine_model}, топливо {card.fuel}",
    ]
    if facts.documents:
        lines.append(
            "Руководства двигателя этого ТС (название — в аргумент document поиска): "
            + "; ".join(facts.documents)
        )
    if facts.check is not None:
        ml = {key: facts.check.get(key) for key in ML_FIELDS}
        lines.append(f"Последняя валидная проверка: {json.dumps(ml, ensure_ascii=False)}")
    else:
        # Без подсказки модель отвечает «проверки нет» вместо вызова инструмента
        lines.append(
            "Валидной проверки в сессии нет: результат проверки получи инструментом "
            "run_diagnostics."
        )
    if facts.scenario is not None:
        lines.append(
            "Ограничения проверки (определены кодом, менять их нельзя): "
            + json.dumps(
                {
                    "constraints": constraints_of(
                        facts.scenario, texts, (facts.check or {}).get("status")
                    )
                },
                ensure_ascii=False,
            )
        )
    if facts.draft is not None:
        lines.append(f"Черновик заявки: {json.dumps(facts.draft, ensure_ascii=False)}")
    return "\n".join(lines)


def prune_history(history: list[Message], limit: int = HISTORY_LIMIT) -> list[Message]:
    """История для запроса: без наблюдений поиска прошлых сообщений, последние `limit` сообщений.

    Вызовы поиска и их результаты выбрасываются вместе, иначе остался бы вызов без ответа.
    Наблюдения текущего цикла сюда не попадают: они живут в самом цикле.
    """
    search_ids: set[str] = set()
    kept: list[Message] = []
    for message in history:
        calls = message.get("tool_calls")
        if message.get("role") == "assistant" and calls:
            search_ids |= {c["id"] for c in calls if c["function"]["name"] == SEARCH_TOOL}
            rest = [c for c in calls if c["function"]["name"] != SEARCH_TOOL]
            if rest:
                kept.append({**message, "tool_calls": rest})
            elif message.get("content"):
                kept.append({k: v for k, v in message.items() if k != "tool_calls"})
        elif message.get("role") == "tool" and message.get("tool_call_id") in search_ids:
            continue
        else:
            kept.append(message)
    recent = kept[-limit:] if limit else []
    while recent and recent[0].get("role") == "tool":
        recent = recent[1:]
    return recent


def build_context(
    system_prompt: str,
    texts: dict[str, str],
    facts: SessionFacts,
    today: date,
    history: list[Message],
    user_message: Message,
) -> list[Message]:
    """system и справочники → факты сессии (карточка ТС, сценарий, дата) → история → сообщение.

    Первое сообщение не зависит от сессии, даты и вопроса: граница кэша ставится на нём.
    Инструменты идут отдельным параметром запроса и тоже не меняются.
    """
    return [
        {"role": "system", "content": f"{system_prompt}\n\n{reference_text(texts)}"},
        {"role": "user", "content": facts_text(facts, today, texts)},
        *prune_history(history),
        user_message,
    ]
