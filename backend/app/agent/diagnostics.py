from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.post import Diagnosis, run_diagnosis
from app.adapters.result import Failure, Ok
from app.agent.context import constraints_of
from app.agent.search import UnavailableSearch
from app.agent.tools import Tool, ToolContext, ToolError
from app.db.checks import add_check, stored_result
from app.db.models import Check, DiagnosticSession
from app.db.sessions import SessionClosedError
from app.rules.engine import PastCheck

ML_FIELDS = (
    "status",
    "anomaly_type",
    "anomaly_title",
    "anomaly_score",
    "confidence",
    "signal_quality",
    "description",
)


class NoArgs(BaseModel):
    pass


def past_checks(db: Session, vehicle_id: str) -> list[PastCheck]:
    """Прошлые проверки ТС из любых сессий, новые сверху."""
    rows = db.scalars(
        select(Check)
        .join(DiagnosticSession, Check.session_id == DiagnosticSession.id)
        .where(DiagnosticSession.vehicle_id == vehicle_id)
        .order_by(Check.checked_at.desc(), Check.id.desc())
    )
    return [PastCheck(check.ml_response, stored_result(check)) for check in rows]


async def run_diagnostics(context: ToolContext, _: NoArgs) -> dict:
    vehicle_id = context.card.vehicle_id
    manual = context.manual_check
    if manual is not None:
        # Демо-режим: выбранная проверка уходит в ML, прогресс поста не меняется
        result = await context.adapters.ml.diagnose(vehicle_id, manual.session_id)
        diagnosis = Diagnosis(check=manual, result=result)
    else:
        diagnosis = await run_diagnosis(context.adapters.post, context.adapters.ml, vehicle_id)
    if diagnosis.exhausted:
        raise ToolError(
            "записанных проверок этого ТС больше нет",
            "Сказать механику, что нужна новая запись звука; диагноз не ставить.",
        )
    outcome = diagnosis.result.value if isinstance(diagnosis.result, Ok) else diagnosis.result
    search = context.search
    manual = (
        (lambda model, title: bool(search.search(model, title)))
        if search.available and not isinstance(search, UnavailableSearch)
        else None
    )
    with context.session_factory() as db:
        session = db.get(DiagnosticSession, context.session_id)
        scenario = context.engine.decide(outcome, context.card, past_checks(db, vehicle_id), manual)
        if isinstance(outcome, dict):
            try:
                add_check(db, session, outcome, scenario)
            except SessionClosedError:
                raise ToolError(
                    "сессия завершена", "Попросить механика начать новую сессию."
                ) from None
    context.decisions.append(scenario)
    ml_status = outcome.get("status") if isinstance(outcome, dict) else None
    observation: dict = {"constraints": constraints_of(scenario, context.texts, ml_status)}
    if isinstance(outcome, Failure):
        observation["failure"] = {"reason": outcome.reason}
    else:
        observation["ml"] = {key: outcome.get(key) for key in ML_FIELDS}
    return observation


DIAGNOSTICS = Tool(
    name="run_diagnostics",
    description=(
        "Получить результат проверки двигателя выбранного ТС: ответ ML и ограничения проверки "
        "(действие, можно ли предлагать заявку, срочность). Аргументов нет."
    ),
    args=NoArgs,
    handler=run_diagnostics,
)
