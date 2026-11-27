import logging
from dataclasses import replace

from app.agent.context import load_facts
from app.agent.kind import INSUFFICIENT_SCENARIOS
from app.agent.loop import AgentResult, Llm
from app.agent.plain import clean_codes
from app.agent.tools import ToolContext, ToolRegistry
from app.db.checks import last_ticketable_check
from app.db.models import DiagnosticSession
from app.db.sessions import SessionClosedError
from app.db.tickets import NoValidCheckError, save_draft
from app.llm.client import LlmUnavailable
from app.rules.result import ScenarioResult

logger = logging.getLogger(__name__)

DRAFT_TOOL = "prepare_ticket_draft"


async def ensure_draft(
    result: AgentResult,
    llm: Llm,
    registry: ToolRegistry,
    context: ToolContext,
    texts: dict[str, str],
) -> AgentResult:
    """Сценарий разрешает заявку, а модель черновик не подготовила — один дозапрос.

    Дозапрос — отдельный вызов вне лимита шагов, только с инструментом черновика. Не получилось —
    вердикт помечается «черновик не готов» (`ticket.draft_ready: false`), механик пересобирает.
    Сценарий без заявки дозапроса не вызывает. К вердикту код добавляет блок `ticket`.
    """
    facts = _facts(context)
    if result.verdict is None:
        return result
    # Сценарий цикла: проверка S19 валидной не считается, из БД сценарий не читается
    scenario = context.decisions[-1] if context.decisions else facts.scenario
    offer = scenario is not None and scenario.ticket != "none"
    usages = list(result.usages)
    if offer and facts.draft is None and scenario.scenario in INSUFFICIENT_SCENARIOS:
        # Руководство ничего не дало: заявку на дефектовку собирает код, модель не нужна
        insufficient_draft(context, scenario, texts)
        facts = _facts(context)
    elif offer and facts.draft is None:
        request = [*result.conversation, {"role": "user", "content": texts["agent.draft_request"]}]
        schemas = [s for s in registry.schemas() if s["function"]["name"] == DRAFT_TOOL]
        try:
            reply = await llm.complete(request, schemas)
        except LlmUnavailable:
            logger.warning("дозапрос черновика не удался: модель недоступна")
        else:
            usages.append(reply.usage)
            for call in reply.message.get("tool_calls") or []:
                function = call.get("function", {})
                if function.get("name") == DRAFT_TOOL:
                    await registry.execute(DRAFT_TOOL, function.get("arguments"))
                    break
            facts = _facts(context)
    block = ticket_block(scenario, result.verdict, texts, offer and facts.draft is not None)
    return replace(result, usages=usages, verdict={**result.verdict, "ticket": block})


def ticket_block(
    scenario: ScenarioResult | None, verdict: dict, texts: dict[str, str], draft_ready: bool
) -> dict:
    """Предложение заявки в вердикте: считает код, фразы и предупреждение — из словаря.

    `checks` — проверки и действия по ремонту из полей агента; нужны там, где заявку предлагают
    с предупреждением.
    """
    if scenario is None or scenario.ticket == "none":
        return {"offer": False, "warning": None, "checks": [], "draft_ready": False}
    warning = texts.get(scenario.ticket_warning) if scenario.ticket_warning else None
    return {
        "offer": True,
        "message": texts["ticket.offer"],
        "warning": warning,
        "checks": list(verdict["agent"].get("repair", [])) if warning else [],
        "draft_ready": draft_ready,
    }


def _facts(context: ToolContext):
    with context.session_factory() as db:
        return load_facts(db, context.session_id, context.card)


def insufficient_draft(
    context: ToolContext, scenario: ScenarioResult, texts: dict[str, str]
) -> None:
    """Черновик при «данных недостаточно»: диагноз и работа заданы кодом, ссылок и запчастей нет.

    Приоритет — срочность сценария (механик правит). К названию неисправности из ML
    добавляется только то, что есть в ответе.
    """
    with context.session_factory() as db:
        session = db.get(DiagnosticSession, context.session_id)
        check = last_ticketable_check(db, session)
        if check is None:
            return
        ml = check.ml_response
        title = ml.get("anomaly_title") or texts.get(f"fault.{ml.get('anomaly_type')}")
        conclusion = texts["ticket.insufficient_conclusion"]
        if title:
            conclusion += " " + texts["ticket.insufficient_title"].format(
                title=clean_codes(title, texts)
            )
        fields = context.ticket_template.ordered(
            {
                "vehicle_id": session.vehicle_id,
                "session_id": check.ml_session_id,
                "anomaly_type": ml.get("anomaly_type"),
                "urgency": scenario.urgency,
                "conclusion": conclusion,
                "operations": [texts["ticket.defect_operation"]],
                "spare_parts": [],
                "references": [],
            }
        )
        try:
            save_draft(db, session, fields)
        except (NoValidCheckError, SessionClosedError):
            logger.warning("черновик при нехватке данных не сохранён")
