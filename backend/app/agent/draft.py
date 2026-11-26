from pydantic import BaseModel, Field

from app.agent.tools import Tool, ToolContext, ToolError
from app.db.checks import last_valid_check, stored_result
from app.db.models import DiagnosticSession
from app.db.sessions import SessionClosedError
from app.db.tickets import NoValidCheckError, save_draft


class Reference(BaseModel):
    manual: str
    pdf_page: int


class DraftArgs(BaseModel):
    conclusion: str = Field(min_length=1, description="Заключение: что неисправно и почему")
    operations: list[str] = Field(min_length=1, description="Что проверить или отремонтировать")
    references: list[Reference] = Field(default_factory=list, description="Документ и страница")
    spare_parts: list[str] = Field(default_factory=list)


async def prepare_ticket_draft(context: ToolContext, args: DraftArgs) -> dict:
    """Только черновик: отправка заявки доступна механику по второй кнопке, не модели."""
    with context.session_factory() as db:
        session = db.get(DiagnosticSession, context.session_id)
        check = last_valid_check(db, session)
        if check is None:
            raise ToolError(
                "в сессии нет валидной проверки",
                "Сначала вызвать run_diagnostics; без проверки черновик не делается.",
            )
        result = stored_result(check)
        if result is not None and result.ticket == "none":
            raise ToolError(
                "по сценарию проверки заявку не предлагают",
                "Не готовить черновик; объяснить механику, что делать по действию сценария.",
            )
        fields = {
            "vehicle_id": session.vehicle_id,
            "session_id": check.ml_session_id,
            "anomaly_type": check.ml_response.get("anomaly_type"),
            "urgency": result.urgency if result else None,
            **args.model_dump(),
        }
        try:
            save_draft(db, session, fields)
        except (NoValidCheckError, SessionClosedError) as error:
            raise ToolError(str(error), "Сообщить механику и не повторять вызов.") from None
    return {
        "draft": "сохранён",
        "next": "Показать черновик механику; отправляет заявку механик по своей кнопке.",
    }


TICKET_DRAFT = Tool(
    name="prepare_ticket_draft",
    description=(
        "Подготовить черновик заявки на дефектовку по последней проверке. Заявка не отправляется: "
        "отправляет механик после двух подтверждений."
    ),
    args=DraftArgs,
    handler=prepare_ticket_draft,
)
