from typing import Literal

Kind = Literal["normal", "anomaly", "insufficient", "failed"]

# Вывода нет: модель не уверена (S14), код не подходит к двигателю (S19), в руководстве пусто (S20)
INSUFFICIENT_SCENARIOS = frozenset({"S14", "S19", "S20"})


def verdict_kind(scenario: str, ml_status: str | None) -> Kind:
    """Вид вердикта по главному сценарию и статусу ML; считает код, модель его не меняет."""
    if ml_status == "normal":
        return "normal"
    if scenario in INSUFFICIENT_SCENARIOS:
        return "insufficient"
    if ml_status == "anomaly":
        return "anomaly"
    return "failed"
