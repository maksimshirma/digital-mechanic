class StubPartsSupplier:
    """Поиск запчастей вне scope хакатона: список всегда пустой."""

    async def find(self, anomaly_type: str, engine_model: str) -> list[str]:
        return []
