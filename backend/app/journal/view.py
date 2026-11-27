import json
from copy import deepcopy

DIAGNOSTICS_TOOL = "run_diagnostics"


def without_scenario(content: dict) -> dict:
    """Запись журнала для экрана: без `scenario`; сохранённая запись не меняется.

    В записи сервиса `observation` — объект, при сбое с ключом `scenario`. В записи шага
    `calls[].observation` — текст JSON; у старых записей `run_diagnostics` в нём есть `scenario`.
    """
    shown = deepcopy(content)
    observation = shown.get("observation")
    if isinstance(observation, dict):
        observation.pop("scenario", None)
    for call in shown.get("calls") or []:
        if call.get("name") == DIAGNOSTICS_TOOL:
            call["observation"] = _text_without_scenario(call.get("observation"))
    return shown


def _text_without_scenario(text: object) -> object:
    if not isinstance(text, str):
        return text
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if not isinstance(data, dict) or "scenario" not in data:
        return text
    del data["scenario"]
    return json.dumps(data, ensure_ascii=False, default=str)
