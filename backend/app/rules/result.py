from dataclasses import asdict, dataclass
from typing import Literal

TicketMode = Literal["none", "offer", "offer_with_warning"]
Urgency = Literal["low", "medium", "high"]


@dataclass(frozen=True)
class ScenarioResult:
    """Итог движка по проверке: главный сценарий и его ограничения.

    `base` — базовый сценарий (S00–S14) или сбой (S30, S40–S44); `modifiers` — применённые
    модификаторы по старшинству. Главный — `scenario`.
    """

    scenario: str
    base: str
    modifiers: tuple[str, ...]
    action: str
    ticket: TicketMode
    urgency: Urgency | None
    notify_chief: bool
    # Ключ текста предупреждения к заявке; только при `offer_with_warning`
    ticket_warning: str | None = None

    def applied(self) -> tuple[str, ...]:
        """Все сценарии проверки: модификаторы и базовый."""
        return (*self.modifiers, self.base)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["modifiers"] = list(self.modifiers)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "ScenarioResult":
        return cls(**{**data, "modifiers": tuple(data["modifiers"])})
