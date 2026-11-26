from pydantic import BaseModel, Field

from app.agent.tools import Tool, ToolContext, ToolError


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, description="Вопрос или название неисправности")


async def search_manual(context: ToolContext, args: SearchArgs) -> dict:
    if not context.search.available:
        raise ToolError(
            "поиск недоступен",
            "Сказать механику, что руководство сейчас недоступно, и рекомендовать дефектовку.",
        )
    passages = context.search.search(context.card.engine_model, args.query)
    return {
        "engine_model": context.card.engine_model,
        "passages": [{"document": p.document, "page": p.page, "text": p.text} for p in passages],
    }


SEARCH_MANUAL = Tool(
    name="search_manual",
    description=(
        "Найти в руководствах двигателя этого ТС проверки, нормативы и неисправности. "
        "Ссылаться на документ и страницу из результата."
    ),
    args=SearchArgs,
    handler=search_manual,
)
