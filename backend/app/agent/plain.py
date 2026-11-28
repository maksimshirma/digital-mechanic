import re

from pydantic import BaseModel

from app.config.plain_language import PlainLanguageConfig

# Код сценария и код неисправности: механику не показываются
SCENARIO_CODE = re.compile(r"\s*\(\s*S\d{2}\s*\)|\bS\d{2}\b")
FAULT_CODE = re.compile(r"\bF(?:0[1-9]|1[0-4])\b")
# Разметка Markdown: интерфейс показывает текст как есть, звёздочки и решётки механику мешают
EMPHASIS = re.compile(r"\*\*|__|`")
HEADING = re.compile(r"^[ \t]*#{1,6}[ \t]+", re.MULTILINE)


def clean_codes(text: str, texts: dict[str, str]) -> str:
    """Убирает коды и разметку: `S..` вырезается, `F..` заменяется названием из справочника,
    `**`, `__`, обратные кавычки и решётки заголовков снимаются."""
    text = HEADING.sub("", EMPHASIS.sub("", text))
    text = SCENARIO_CODE.sub("", text)
    text = FAULT_CODE.sub(lambda m: texts.get(f"fault.{m.group(0)}", ""), text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"\s+([,.;:])", r"\1", text).strip()


def clean_blocks(blocks: BaseModel, names: list[str], texts: dict[str, str]) -> BaseModel:
    """Коды вырезаются из каждого пункта полей-списков; опустевшие пункты пропадают."""
    changes = {
        name: [cleaned for item in getattr(blocks, name) if (cleaned := clean_codes(item, texts))]
        for name in names
    }
    return blocks.model_copy(update=changes)


def over_limits(blocks: BaseModel, names: list[str], plain: PlainLanguageConfig) -> list[str]:
    """Поля, в которых пунктов больше `max_items` или есть пункт длиннее `max_item_length`."""
    return [
        name
        for name in names
        if len(getattr(blocks, name)) > plain.max_items
        or any(len(item) > plain.max_item_length for item in getattr(blocks, name))
    ]


def fit_limits(blocks: BaseModel, names: list[str], plain: PlainLanguageConfig) -> BaseModel:
    """Исправление кодом: слишком длинные пункты отбрасываются, список обрезается."""
    changes = {
        name: [i for i in getattr(blocks, name) if len(i) <= plain.max_item_length][
            : plain.max_items
        ]
        for name in names
    }
    return blocks.model_copy(update=changes)
