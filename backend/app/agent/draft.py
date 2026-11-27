from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, create_model

from app.agent.tools import Tool, ToolContext, ToolError
from app.config.ticket_template import TicketTemplate
from app.db.checks import last_ticketable_check, stored_result
from app.db.models import DiagnosticSession
from app.db.sessions import SessionClosedError
from app.db.tickets import NoValidCheckError, save_draft


class Reference(BaseModel):
    manual: str
    pdf_page: int


def draft_args(template: TicketTemplate) -> type[BaseModel]:
    """Схема аргументов инструмента: длины и число пунктов берутся из шаблона заявки."""
    operation = Annotated[
        str, StringConstraints(min_length=1, max_length=template.operations.max_length)
    ]
    return create_model(
        "DraftArgs",
        conclusion=(
            str,
            Field(
                min_length=1,
                max_length=template.conclusion.max_length,
                description="Заключение: что неисправно и почему",
            ),
        ),
        operations=(
            list[operation],
            Field(
                min_length=template.operations.min_items,
                max_length=template.operations.max_items,
                description="Что проверить или отремонтировать",
            ),
        ),
        references=(
            list[Reference],
            Field(default_factory=list, description="Документ и страница"),
        ),
        spare_parts=(list[str], Field(default_factory=list)),
    )


def tool_description(template: TicketTemplate) -> str:
    """Описание инструмента вместе с правилами формулировок из шаблона заявки."""
    conclusion = " ".join(template.conclusion.rules)
    operations = " ".join(template.operations.rules)
    return (
        "Подготовить черновик заявки на дефектовку по последней проверке. Заявка не отправляется: "
        "отправляет механик после двух подтверждений. "
        f"Заключение (до {template.conclusion.max_length} символов): {conclusion} "
        f"Работы ({template.operations.min_items}–{template.operations.max_items} пунктов, "
        f"каждый до {template.operations.max_length} символов): {operations}"
    )


def ticket_draft_tool(template: TicketTemplate) -> Tool:
    async def prepare_ticket_draft(context: ToolContext, args: BaseModel) -> dict:
        """Только черновик: отправка заявки доступна механику по второй кнопке, не модели."""
        with context.session_factory() as db:
            session = db.get(DiagnosticSession, context.session_id)
            check = last_ticketable_check(db, session)
            if check is None:
                raise ToolError(
                    "в сессии нет валидной проверки",
                    "Сначала вызвать run_diagnostics; без проверки черновик не делается.",
                )
            result = stored_result(check)
            if result is not None and result.ticket == "none":
                raise ToolError(
                    "по ограничениям проверки заявку не предлагают",
                    "Не готовить черновик; объяснить механику, что делать по действию проверки.",
                )
            fields = template.ordered(
                {
                    "vehicle_id": session.vehicle_id,
                    "session_id": check.ml_session_id,
                    "anomaly_type": check.ml_response.get("anomaly_type"),
                    "urgency": result.urgency if result else None,
                    **args.model_dump(),
                }
            )
            try:
                save_draft(db, session, fields)
            except (NoValidCheckError, SessionClosedError) as error:
                raise ToolError(str(error), "Сообщить механику и не повторять вызов.") from None
        return {
            "draft": "сохранён",
            "next": "Показать черновик механику; отправляет заявку механик по своей кнопке.",
        }

    return Tool(
        name="prepare_ticket_draft",
        description=tool_description(template),
        args=draft_args(template),
        handler=prepare_ticket_draft,
    )
