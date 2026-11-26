from dataclasses import dataclass

from app.adapters.vehicles import VehicleCard

# Буквы российских номеров, похожие на латинские: кириллица -> латиница
CYRILLIC_TO_LATIN = str.maketrans("АВЕКМНОРСТУХ", "ABEKMHOPCTYX")
_SEPARATORS = " -\t\n "


def normalize_plate(raw: str) -> str:
    """Верхний регистр, без пробелов и дефисов, кириллица номерных букв — латиницей."""
    cleaned = "".join(ch for ch in raw if ch not in _SEPARATORS)
    return cleaned.upper().translate(CYRILLIC_TO_LATIN)


@dataclass(frozen=True)
class PlateLookup:
    """Итог поиска номера в списке ТС: найденная карточка или явное «не найден»."""

    plate: str
    card: VehicleCard | None

    @property
    def found(self) -> bool:
        return self.card is not None


def find_by_plate(raw: str, cards: list[VehicleCard]) -> PlateLookup:
    """Ищет ТС по номеру; номера в списке сравниваются в том же нормализованном виде."""
    plate = normalize_plate(raw)
    if plate:
        for card in cards:
            if normalize_plate(card.vehicle_id) == plate:
                return PlateLookup(plate, card)
    return PlateLookup(plate, None)
