import asyncio
import logging

from pydantic import BaseModel, Field

from app.agent.tools import Tool, ToolContext, ToolError

logger = logging.getLogger(__name__)


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, description="Вопрос или название неисправности")


async def search_manual(context: ToolContext, args: SearchArgs) -> dict:
    if not context.search.available:
        raise ToolError(
            "поиск недоступен",
            "Сказать механику, что руководство сейчас недоступно, и рекомендовать дефектовку.",
        )
    engine_model = context.card.engine_model
    try:
        # Эмбеддинг запроса считается на CPU: в потоке, чтобы не держать цикл событий
        passages = await asyncio.to_thread(context.search.search, engine_model, args.query)
    except Exception:
        logger.exception("поиск по руководству упал: %s, %s", engine_model, args.query)
        raise ToolError(
            "ошибка поиска, повтори",
            "Повторить вызов один раз; если снова ошибка, сказать механику, что поиск сейчас "
            "не работает, и рекомендовать дефектовку. Это не значит, что данных в руководстве нет.",
        ) from None
    if not passages:
        return {
            "passages": [],
            "no_data": f"в руководстве на {engine_model} нет данных по «{args.query}»",
            "hint": "Сказать «данных недостаточно» и рекомендовать дефектовку; "
            "не отвечать по памяти и не ссылаться на другие руководства.",
        }
    return {
        "passages": [
            {
                "source": f"{p.document}, стр. {p.page}",
                "document": p.document,
                "page": p.page,
                "text": p.text,
            }
            for p in passages
        ],
        "engine_model": engine_model,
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
