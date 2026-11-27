import re

from app.config.glossary import GlossaryConfig

# Н·м и его написания: «Н·м», «Н∙м», «Н.м», «Н*м», «Н м», «Нм»
_NEWTON_METER = re.compile(r"(?<![А-Яа-яЁё])Н\s?[·∙•.*]?\s?м(?![а-яё])")
_KGF_METER = re.compile(r"(?<![А-Яа-яЁё])кгс\s?[·∙•.*]?\s?м(?![а-яё])", re.I)
_KGF_CM2 = re.compile(r"кгс\s?/\s?см\s?[²2]?", re.I)
_DECIMAL = re.compile(r"(?<=\d)[,.](?=\d)")
_INTERVAL = re.compile(r"(?<=\d)\s*[-–—…]+\s*(?=\d)|(?<=\d)\.{2,}(?=\d)")


def normalize_for_words(text: str) -> str:
    """Текст для поиска по словам: единицы и числа остаются токенами, а не рассыпаются.

    - «Н·м», «Н∙м», «Н м» -> «нм»; «кгс·м» -> «кгсм»; «кгс/см²» -> «кгссм2»;
    - десятичная запятая или точка остаётся внутри числа: «0,25» -> «0_25» (один токен);
    - интервал «240-260», «240…260» -> два числа «240 260».
    """
    text = _NEWTON_METER.sub("нм", text)
    text = _KGF_METER.sub("кгсм", text)
    text = _KGF_CM2.sub("кгссм2", text)
    text = _DECIMAL.sub("_", text)
    return _INTERVAL.sub(" ", text)


def _contains(text: str, phrase: str, *, exact: bool = False) -> bool:
    """Фраза есть в тексте как отдельное слово; сокращения ищутся с учётом регистра."""
    if not exact:
        text, phrase = text.casefold(), phrase.casefold()
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None


class Glossary:
    """Расширяет запрос поиска по словам сокращениями, полными названиями и соседними единицами.

    Расширяется только запрос BM25: эмбеддинг считается по исходному вопросу. Сокращение
    узнаётся только с тем же регистром («ТО» не путается со словом «то»).
    """

    def __init__(self, config: GlossaryConfig | None = None) -> None:
        config = config or GlossaryConfig()
        self._terms = [(term, forms) for term, forms in config.terms.items()]
        self._units = [list(group) for group in config.units]

    def expand(self, query: str) -> str:
        extra: list[str] = []

        def add(members: list[str]) -> None:
            extra.extend(m for m in members if not _contains(query, m) and m not in extra)

        for term, forms in self._terms:
            if _contains(query, term, exact=True) or any(_contains(query, f) for f in forms):
                add([term, *forms])
        for group in self._units:
            if any(_contains(query, unit) for unit in group):
                add(group)
        return f"{query} {' '.join(extra)}" if extra else query
