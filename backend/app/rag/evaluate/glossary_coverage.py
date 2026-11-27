import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.config.glossary import GlossaryConfig
from app.config.manuals import ManualsConfig

MIN_COUNT = 3  # кандидаты, встречающиеся реже, не показываются
REQUIRED_COUNT = 5  # кандидаты с такой частотой должны быть в словаре
_ABBREVIATION = re.compile(r"(?<![\w-])[А-ЯЁA-Z]{2,6}(?:-\d)?(?![\w-])")
# Не слово с заглавными буквами в заголовке, если в тексте оно же встречается строчным
_LOWERCASE_WORD_LIMIT = 2
_UNITS = {
    "кгс·м": r"кгс\s?[·∙.*]?\s?м(?![а-яё])",
    "Н·м": r"(?<![А-Яа-яЁё])Н\s?[·∙•.*]\s?м(?![а-яё])",
    "кПа": r"(?<![А-Яа-яЁё])кПа",
    "МПа": r"(?<![А-Яа-яЁё])МПа",
    "бар": r"\d\s?бар(?![а-яё])",
    "кгс/см²": r"кгс\s?/\s?см\s?[²2]?",
    "мм вод. ст.": r"мм\s?вод\.?\s?ст",
    "мм рт. ст.": r"мм\s?рт\.?\s?ст",
    "л.с.": r"л\.\s?с\.",
    "кВт": r"кВт",
    "об/мин": r"об\s?/\s?мин",
    "мин-1": r"мин\s?[-–−]\s?1|мин⁻¹",
    "°С": r"°\s?[СC]",
    "мм": r"\d\s?мм(?![а-яё])",
    "см³": r"см\s?[³3]",
}


@dataclass(frozen=True)
class Candidate:
    """Сокращение или единица из PDF: сколько раз встречается и есть ли она в словаре."""

    name: str
    count: int
    covered: bool
    unit: bool


def known_names(config: GlossaryConfig) -> set[str]:
    """Всё, что словарь знает: сокращения, их полные названия, единицы групп и «ignore»."""
    names = set(config.terms) | set(config.ignore)
    names |= {form for forms in config.terms.values() for form in forms}
    names |= {unit for group in config.units for unit in group}
    return {name.casefold() for name in names}


def pdf_text(path: Path) -> str:
    with pymupdf.open(path) as pdf:
        return "\n".join(page.get_text() for page in pdf)


def collect(texts: list[str]) -> tuple[Counter[str], Counter[str]]:
    """Сокращения (2–6 заглавных букв) и единицы по всем текстам."""
    abbreviations: Counter[str] = Counter()
    units: Counter[str] = Counter()
    for text in texts:
        found = Counter(_ABBREVIATION.findall(text))
        for word, count in found.items():
            if (
                len(re.findall(rf"(?<!\w){re.escape(word.lower())}(?!\w)", text))
                < _LOWERCASE_WORD_LIMIT
            ):
                abbreviations[word] += count
        for unit, pattern in _UNITS.items():
            units[unit] += len(re.findall(pattern, text))
    return abbreviations, units


def coverage(manuals: ManualsConfig, source_dir: Path, config: GlossaryConfig) -> list[Candidate]:
    texts = [pdf_text(source_dir / entry.file) for entry in manuals.manuals]
    abbreviations, units = collect(texts)
    known = known_names(config)
    candidates = [
        Candidate(name, count, name.casefold() in known, unit=False)
        for name, count in abbreviations.items()
        if count >= MIN_COUNT
    ] + [
        Candidate(name, count, name.casefold() in known, unit=True)
        for name, count in units.items()
        if count >= MIN_COUNT
    ]
    return sorted(candidates, key=lambda c: (-c.count, c.name))


def missing(candidates: list[Candidate]) -> list[Candidate]:
    """Не покрытые словарём и встречающиеся не реже `REQUIRED_COUNT`."""
    return [c for c in candidates if not c.covered and c.count >= REQUIRED_COUNT]


def render_coverage(candidates: list[Candidate]) -> str:
    lost = missing(candidates)
    lines = [
        f"Кандидатов (≥ {MIN_COUNT} раз): {len(candidates)}, в словаре "
        f"{sum(c.covered for c in candidates)}; "
        f"не покрыто с частотой ≥ {REQUIRED_COUNT}: {len(lost)}",
        "",
        "| Кандидат | Вид | Частота | В словаре |",
        "|---|---|---|---|",
    ]
    for c in candidates:
        mark = "да" if c.covered else "**нет**" if c.count >= REQUIRED_COUNT else "нет"
        lines.append(f"| {c.name} | {'единица' if c.unit else 'сокращение'} | {c.count} | {mark} |")
    return "\n".join(lines) + "\n"
