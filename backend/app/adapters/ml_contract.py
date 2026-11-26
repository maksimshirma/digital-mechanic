import re

STATUSES = {"normal", "anomaly", "check_failed"}
SIGNAL_QUALITIES = {"good", "warning", "bad"}
ANOMALY_CODE = re.compile(r"^F(0[1-9]|1[0-4])$")


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def contract_violations(body: dict, vehicle_id: str, session_id: str) -> list[str]:
    """Нарушения контракта `/diagnose` в ответе 200; пустой список — ответ годен.

    Лишние поля не нарушение. `anomaly` со score < 0.5 не проверяется: это свойство модели.
    """
    found: list[str] = []
    if body.get("vehicle_id") != vehicle_id:
        found.append(f"vehicle_id {body.get('vehicle_id')!r} не совпал с запросом")
    if body.get("session_id") != session_id:
        found.append(f"session_id {body.get('session_id')!r} не совпал с запросом")

    status = body.get("status")
    if status not in STATUSES:
        found.append(f"неизвестный status {status!r}")
    if body.get("signal_quality") not in SIGNAL_QUALITIES:
        found.append(f"неизвестный signal_quality {body.get('signal_quality')!r}")

    code = body.get("anomaly_type")
    if code is not None and not (isinstance(code, str) and ANOMALY_CODE.match(code)):
        found.append(f"код неисправности {code!r} вне F01–F14")
    for name in ("anomaly_score", "confidence"):
        value = body.get(name)
        if value is not None and not (_is_number(value) and 0 <= value <= 1):
            found.append(f"{name} {value!r} вне диапазона 0–1")

    if status == "anomaly" and code is None:
        found.append("anomaly без anomaly_type")
    if status == "normal" and code is not None:
        found.append("normal с anomaly_type")
    if status == "check_failed":
        for name in ("anomaly_score", "confidence"):
            if body.get(name) is not None:
                found.append(f"check_failed с {name}")
    return found
