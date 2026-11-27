import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.agent.kind import INSUFFICIENT_SCENARIOS
from app.config.ticket_template import TicketTemplate
from app.db.checks import last_ticketable_check, stored_result
from app.db.models import DiagnosticSession, Draft
from app.db.search import get_journal
from app.hooks.alerts import HookAlerts

SEARCH_TOOL = "search_manual"
STEP_KIND = "step"

URGENCIES = ("low", "medium", "high")

# Пара «документ, страница» ссылки заявки или выдачи поиска
Reference = tuple[str, int]


@dataclass(frozen=True)
class Violation:
    """Нарушение перед отправкой: код для кода и текст механику из словаря."""

    code: str
    message: str


def check_ticket(
    db: Session,
    session: DiagnosticSession,
    draft: Draft,
    template: TicketTemplate,
    texts: dict[str, str],
    found_references: set[Reference] | None = None,
) -> list[Violation]:
    """Хук перед отправкой заявки: собирает все нарушения, в ТОиР при них ничего не уходит.

    `found_references` — пары «документ, страница» из выдач поиска сессии; без них проверяется
    только, что ссылки есть.
    """
    codes: list[str] = []
    fields = draft.fields

    if draft.first_confirmed_at is None or draft.second_confirmed_at is None:
        codes.append("not_confirmed")

    check = last_ticketable_check(db, session)
    result = stored_result(check) if check else None
    if check is None or (result is not None and result.ticket == "none"):
        codes.append("ticket_not_allowed")
    if check is None or fields.get("anomaly_type") != check.ml_response.get("anomaly_type"):
        codes.append("anomaly_mismatch")

    # Без данных в руководстве ссылок нет и быть не может: S14, S19, S20
    no_references_ok = result is not None and result.scenario in INSUFFICIENT_SCENARIOS
    if not _references_ok(fields.get("references"), found_references, no_references_ok):
        codes.append("reference_not_found")
    if not _edit_ok(fields):
        codes.append("invalid_edit")
    if _too_long(fields, template):
        codes.append("too_long")

    params = {
        "conclusion_max": template.conclusion.max_length,
        "operations_max": template.operations.max_items,
        "operation_max": template.operations.max_length,
    }
    return [Violation(code, texts[f"ticket.violation.{code}"].format(**params)) for code in codes]


def _references_ok(
    references: object, found: set[Reference] | None, empty_ok: bool = False
) -> bool:
    if not isinstance(references, list) or (not references and not empty_ok):
        return False
    pairs = []
    for reference in references:
        if not isinstance(reference, dict):
            return False
        manual, page = reference.get("manual"), reference.get("pdf_page")
        if not isinstance(manual, str) or not isinstance(page, int) or page < 1:
            return False
        pairs.append((manual, page))
    return found is None or all(pair in found for pair in pairs)


def _edit_ok(fields: dict) -> bool:
    operations = fields.get("operations")
    conclusion = fields.get("conclusion")
    return (
        fields.get("urgency") in URGENCIES
        and isinstance(operations, list)
        and bool(operations)
        and all(isinstance(item, str) and item.strip() for item in operations)
        and isinstance(conclusion, str)
        and bool(conclusion.strip())
    )


def _too_long(fields: dict, template: TicketTemplate) -> bool:
    conclusion = fields.get("conclusion")
    operations = fields.get("operations")
    if isinstance(conclusion, str) and len(conclusion) > template.conclusion.max_length:
        return True
    if not isinstance(operations, list):
        return False
    if len(operations) > template.operations.max_items:
        return True
    return any(
        isinstance(item, str) and len(item) > template.operations.max_length for item in operations
    )


def journal_references(db: Session, session_id: int, engine_model: str) -> set[Reference]:
    """Пары «документ, страница» из выдач поиска этой сессии по двигателю ТС.

    Берутся наблюдения `search_manual` из шагов журнала; ошибки поиска, выдачи по другому
    двигателю и записи не-шагов (вызовы сервисов, тревоги) не учитываются.
    """
    found: set[Reference] = set()
    for step in get_journal(db, session_id):
        if step.content.get("kind") != STEP_KIND:
            continue
        for call in step.content.get("calls") or []:
            if call.get("name") != SEARCH_TOOL:
                continue
            observation = _observation(call.get("observation"))
            if observation.get("engine_model") != engine_model:
                continue
            for passage in observation.get("passages") or []:
                found.add((passage["document"], passage["page"]))
    return found


def _observation(raw: object) -> dict:
    """Наблюдение шага: JSON-текст или словарь; предупреждение о повторе снимается."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if not isinstance(raw, dict):
        return {}
    inner = raw.get("result") if "warning" in raw else raw
    return inner if isinstance(inner, dict) else {}


def verify_ticket(
    db: Session,
    session: DiagnosticSession,
    draft: Draft,
    template: TicketTemplate,
    texts: dict[str, str],
    engine_model: str,
    alerts: HookAlerts,
) -> list[Violation]:
    """Хук отправки целиком: проверки черновика и ссылок по журналу сессии.

    Отказ пишет тревогу `hook_denied` с кодами нарушений.
    """
    found = journal_references(db, session.id, engine_model)
    violations = check_ticket(db, session, draft, template, texts, found)
    if violations:
        alerts.hook_denied("Отказ перед отправкой заявки: " + ", ".join(v.code for v in violations))
    return violations
