import json
import re
from collections.abc import Callable
from dataclasses import dataclass

from app.agent.quantities import Quantity, UnitTable
from app.hooks.alerts import HookAlerts

# Фрагмент руководства из выдачи поиска: документ, страница PDF, текст
Pair = tuple[str, int]

# «стр. 12», «страница 12»: после названия документа в ответе чата
PAGE_MENTION = re.compile(r"(?:стр\.?|страниц[аеуы]?)\s*(\d+)", re.IGNORECASE)
# Ответ «в базе нет информации» ссылки не требует
NO_DATA = re.compile(r"недостаточно|нет информации|нет данных", re.IGNORECASE)
# Название документа должно стоять не дальше этого числа символов перед «стр. N»
TITLE_REACH = 120


@dataclass(frozen=True)
class Fragment:
    document: str
    page: int
    text: str


def observations(messages: list[dict]) -> list[dict]:
    """Результаты инструментов цикла как словари; предупреждение о повторе снимается."""
    found = []
    for message in messages:
        if message.get("role") != "tool":
            continue
        try:
            data = json.loads(message["content"])
        except ValueError:
            continue
        if isinstance(data, dict):
            found.append(data.get("result", data) if "warning" in data else data)
    return found


def step_fragments(messages: list[dict]) -> list[Fragment]:
    """Фрагменты из выдач поиска этого шага (обращения к агенту); показанный рисунок —
    фрагмент с подписью вместо текста."""
    return [
        Fragment(p["document"], p["page"], p.get("text", p.get("caption", "")))
        for observation in observations(messages)
        for key in ("passages", "figures")
        for p in observation.get(key, [])
    ]


def cited_text(fragments: list[Fragment], pairs: set[Pair]) -> list[str]:
    return [f.text for f in fragments if (f.document, f.page) in pairs]


@dataclass(frozen=True)
class ChatCheck:
    """Итог проверки ответа в чате: ссылки в порядке появления и нарушения."""

    cited: set[Pair]
    bad_references: list[str]
    bad_numbers: list[Quantity]
    # Поиск вернул фрагменты, а ответ не сослался ни на один и не сказал «нет информации»
    missing_reference: bool = False
    # Поиск ничего не нашёл, а ответ не сказал «нет информации»: ответ без опоры на руководство
    unsupported: bool = False

    @property
    def ok(self) -> bool:
        return (
            not self.bad_references
            and not self.bad_numbers
            and not self.missing_reference
            and not self.unsupported
        )

    def problem(self) -> str:
        parts = []
        if self.bad_references:
            parts.append("ссылки не из найденного: " + "; ".join(self.bad_references))
        if self.bad_numbers:
            parts.append(
                "числа нет в процитированных фрагментах: "
                + ", ".join(str(q) for q in self.bad_numbers)
            )
        if self.missing_reference:
            parts.append("ответ с фактом из руководства без ссылки «документ, стр. N»")
        if self.unsupported:
            parts.append("поиск ничего не нашёл, нужен ответ «данных недостаточно»")
        return "; ".join(parts)


def check_chat_answer(
    text: str, fragments: list[Fragment], table: UnitTable, searched: bool = False
) -> ChatCheck:
    """Ссылки «документ, стр. N» ответа сверяются с выдачей шага, числа — с цитатами.

    Ответ при найденных фрагментах без единой ссылки — нарушение, кроме «нет информации».
    С `searched` (поиск в шаге был) ответ при пустой выдаче — тоже, кроме «нет информации».

    Ссылка проверена, если не дальше TITLE_REACH символов перед «стр. N» стоит название
    документа из выдачи и пара «документ + страница» в выдаче есть.
    """
    found = {(f.document, f.page) for f in fragments}
    titles = {f.document for f in fragments}
    cited: set[Pair] = set()
    bad: list[str] = []
    for mention in PAGE_MENTION.finditer(text):
        page = int(mention.group(1))
        before = text[max(0, mention.start() - TITLE_REACH) : mention.start()].casefold()
        documents = [t for t in titles if t.casefold() in before]
        pair = next(((d, page) for d in documents if (d, page) in found), None)
        if pair is not None:
            cited.add(pair)
        else:
            bad.append(mention.group(0))
    bad_numbers = table.missing(text, cited_text(fragments, cited))
    no_data = bool(NO_DATA.search(text))
    missing = bool(fragments) and not cited and not no_data
    unsupported = searched and not fragments and not no_data
    return ChatCheck(cited, bad, bad_numbers, missing, unsupported)


@dataclass(frozen=True)
class ResponseHook:
    """Хук перед ответом механику: единицы для сверки чисел, тревога, цитаты, текст отказа."""

    units: UnitTable
    alerts: HookAlerts
    # Записывает названия документов в цитаты сессии
    cite: Callable[[list[str]], None]
    insufficient: str
