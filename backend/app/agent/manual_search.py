import asyncio
import logging
from dataclasses import replace

from pydantic import BaseModel, Field

from app.agent.tools import Tool, ToolContext, ToolError

logger = logging.getLogger(__name__)


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, description="Вопрос или название неисправности")
    document: str | None = Field(
        default=None,
        description=(
            "Название руководства из списка руководств этого ТС, если механик просит искать "
            "в конкретном (по эксплуатации, по ремонту). Без него поиск идёт по всем."
        ),
    )


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def _available(context: ToolContext) -> None:
    if not context.search.available:
        raise ToolError(
            "поиск недоступен",
            "Сказать механику, что руководство сейчас недоступно, и рекомендовать дефектовку.",
        )


def _document(context: ToolContext, document: str | None) -> str | None:
    """Точное название руководства этого ТС; неизвестное — ошибка со списком доступных."""
    if document is None:
        return None
    available = context.search.documents(context.card.engine_model)
    title = next((title for title in available if _same(title, document)), None)
    if title is None:
        raise ToolError(
            "нет такого руководства для этого ТС",
            f"Доступные руководства: {'; '.join(available) or 'нет'}. "
            "Передать название точно или не указывать document.",
        )
    return title


async def search_manual(context: ToolContext, args: SearchArgs) -> dict:
    _available(context)
    engine_model = context.card.engine_model
    document = _document(context, args.document)
    try:
        # Эмбеддинг запроса считается на CPU: в потоке, чтобы не держать цикл событий
        passages = await asyncio.to_thread(
            context.search.search, engine_model, args.query, document
        )
    except Exception:
        logger.exception("поиск по руководству упал: %s, %s", engine_model, args.query)
        raise ToolError(
            "ошибка поиска, повтори",
            "Повторить вызов один раз; если снова ошибка, сказать механику, что поиск сейчас "
            "не работает, и рекомендовать дефектовку. Это не значит, что данных в руководстве нет.",
        ) from None
    if not passages and document:
        # Одно руководство — ещё не вся литература двигателя: сначала искать по всем
        return {
            "passages": [],
            "no_data": f"в руководстве «{document}» нет данных по «{args.query}»",
            "hint": "Повторить поиск без document: по всем руководствам двигателя этого ТС. "
            "Не отвечать по памяти.",
        }
    if not passages:
        return {
            "passages": [],
            "no_data": f"во всех руководствах на {engine_model} нет данных по «{args.query}»",
            "hint": "Сказать «данных недостаточно» и рекомендовать дефектовку; "
            "не отвечать по памяти и не ссылаться на другие руководства.",
        }
    context.found_pages.update((p.document, p.page) for p in passages)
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


def search_manual_tool(documents: list[str]) -> Tool:
    """Инструмент поиска; в описании — руководства двигателя этого ТС."""
    if not documents:
        return SEARCH_MANUAL
    listing = f" Руководства двигателя этого ТС: {'; '.join(documents)}."
    return replace(SEARCH_MANUAL, description=SEARCH_MANUAL.description + listing)


SEARCH_MANUAL = Tool(
    name="search_manual",
    description=(
        "Найти в руководствах двигателя этого ТС проверки, нормативы и неисправности. "
        "Ссылаться на документ и страницу из результата."
    ),
    args=SearchArgs,
    handler=search_manual,
)


class FigureArgs(BaseModel):
    query: str = Field(
        min_length=1,
        description="Номер или название рисунка словами механика: «рис. 8», «натяжение ремня»",
    )
    document: str | None = Field(
        default=None,
        description="Название руководства из списка руководств этого ТС; без него — по всем.",
    )


async def show_figures(context: ToolContext, args: FigureArgs) -> dict:
    _available(context)
    engine_model = context.card.engine_model
    document = _document(context, args.document)
    try:
        # Эмбеддинг запроса считается на CPU: в потоке, чтобы не держать цикл событий
        found = await asyncio.to_thread(
            context.search.figures,
            engine_model,
            args.query,
            document,
            frozenset(context.found_pages),
        )
    except Exception:
        logger.exception("поиск рисунков упал: %s, %s", engine_model, args.query)
        raise ToolError(
            "ошибка поиска рисунков, повтори",
            "Повторить вызов один раз; если снова ошибка, сказать механику, что рисунки сейчас "
            "недоступны. Это не значит, что такого рисунка в руководствах нет.",
        ) from None
    if not found:
        return {
            "figures": [],
            "no_data": f"в руководствах на {engine_model} нет рисунка по «{args.query}»",
            "hint": "Сказать механику, что такого рисунка в руководствах нет; "
            "рисунок не описывать по памяти.",
        }
    shown = {figure.id for figure in context.figures}
    context.figures.extend(figure for figure in found if figure.id not in shown)
    return {
        "figures": [
            {
                "source": f"{f.document}, стр. {f.page}",
                "document": f.document,
                "page": f.page,
                "caption": f.caption,
            }
            for f in found
        ],
        "hint": "Рисунки уже показаны механику под ответом. Коротко назови их подписи "
        "со ссылкой «документ, стр. N»; содержимое рисунка не придумывай.",
    }


SHOW_FIGURES = Tool(
    name="show_figures",
    description=(
        "Показать механику рисунки из руководств двигателя этого ТС по номеру или подписи, "
        "когда он просит рисунок, схему или картинку."
    ),
    args=FigureArgs,
    handler=show_figures,
)
