import re
from dataclasses import dataclass
from typing import Literal

from app.adapters.vehicles import VehicleCard
from app.agent.entry import user_content
from app.agent.loop import Llm
from app.agent.plate import find_by_plate, normalize_plate

# Нормализованный номер: буквы и цифры, длина российского номера с запасом
_PLATE_SHAPE = re.compile(r"^[A-Z0-9]{6,10}$")

Status = Literal["candidate", "not_found", "unread"]


@dataclass(frozen=True)
class PlateResult:
    """Итог распознавания: кандидат из списка ТС или выбор из списка (не найден, не прочитан).

    Сессию результат не создаёт: ТС подтверждает механик.
    """

    status: Status
    plate: str | None = None
    card: VehicleCard | None = None


async def recognize_plate(
    llm: Llm, texts: dict[str, str], image: str, cards: list[VehicleCard]
) -> PlateResult:
    """Фото → LLM → номер → кириллица в латиницу → поиск в списке ТС."""
    unreadable = texts["plate.unreadable"]
    messages = [
        {"role": "system", "content": texts["plate.system_prompt"].format(unreadable=unreadable)},
        user_content("Номер на фото:", [image]),
    ]
    reply = await llm.complete(messages, None)
    answer = (reply.message.get("content") or "").strip()
    plate = normalize_plate(answer)
    if not plate or plate == normalize_plate(unreadable) or not _PLATE_SHAPE.match(plate):
        return PlateResult("unread")
    lookup = find_by_plate(plate, cards)
    if lookup.found:
        return PlateResult("candidate", lookup.plate, lookup.card)
    return PlateResult("not_found", lookup.plate)
