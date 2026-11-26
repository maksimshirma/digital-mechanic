from dataclasses import dataclass

from app.adapters.parts import StubPartsSupplier
from app.adapters.ports import (
    MlAdapter,
    PartsSupplier,
    PostStation,
    ToirAdapter,
    VehicleRegistry,
)


@dataclass(frozen=True)
class Adapters:
    ml: MlAdapter
    toir: ToirAdapter
    registry: VehicleRegistry
    post: PostStation
    parts: PartsSupplier


def build_adapters(
    *,
    ml: MlAdapter,
    toir: ToirAdapter,
    registry: VehicleRegistry,
    post: PostStation,
) -> Adapters:
    """Единственное место, где выбираются реализации; остальной код видит только интерфейсы.

    Рабочий пост и поставщик запчастей подключаются заменой реализации здесь.
    """
    return Adapters(ml=ml, toir=toir, registry=registry, post=post, parts=StubPartsSupplier())
