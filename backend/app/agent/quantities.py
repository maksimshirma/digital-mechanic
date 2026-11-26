import re
from dataclasses import dataclass
from decimal import Decimal

from app.config.units import UnitsConfig

# Число, не продолжающее другое число или обозначение: «0,5», «12», но не «F08» и не «1.2.3»
NUMBER = r"(?<![\w.,])(\d+(?:[.,]\d+)?)"
# Единица не должна продолжаться буквой или цифрой: «5 мин» — не «5 м»
UNIT_END = r"(?![\w])"
GAP = r"[   ]?"


@dataclass(frozen=True)
class Quantity:
    """Число с единицей: значение нормализовано, единица приведена к основной записи."""

    value: Decimal
    unit: str

    def __str__(self) -> str:
        return f"{self.value:f} {self.unit}"


class UnitTable:
    """Единицы из config/units.yaml: поиск пар «число + единица» в тексте."""

    def __init__(self, config: UnitsConfig) -> None:
        self._canonical: dict[str, str] = {}
        for unit, spellings in config.units.items():
            for spelling in (unit, *spellings):
                self._canonical[spelling.casefold()] = unit
        longest_first = sorted(self._canonical, key=len, reverse=True)
        alternatives = "|".join(re.escape(spelling) for spelling in longest_first)
        self._pattern = re.compile(f"{NUMBER}{GAP}({alternatives}){UNIT_END}", re.IGNORECASE)

    def extract(self, text: str) -> list[Quantity]:
        """Пары «число + единица» текста; запятая равна точке, числа без единицы не берутся."""
        found = []
        for match in self._pattern.finditer(text):
            value = Decimal(match.group(1).replace(",", ".")).normalize()
            found.append(Quantity(value, self._canonical[match.group(2).casefold()]))
        return found

    def missing(self, answer: str, fragments: list[str]) -> list[Quantity]:
        """Пары из ответа, которых нет ни в одном из фрагментов, без повторов."""
        known = {q for fragment in fragments for q in self.extract(fragment)}
        missing: list[Quantity] = []
        for quantity in self.extract(answer):
            if quantity not in known and quantity not in missing:
                missing.append(quantity)
        return missing
