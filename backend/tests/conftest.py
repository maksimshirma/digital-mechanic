import json
import os
import tempfile
from pathlib import Path

# Рабочая конфигурация для тестов: задаётся до импорта app.main и перекрывает .env
_tmp = Path(tempfile.mkdtemp(prefix="dm-test-"))
(_tmp / "mock").mkdir()
(_tmp / "manuals").mkdir()
# По ТС на каждую модель двигателя из config/manuals.yaml: иначе старт не пройдёт проверку
_FLEET = [
    {
        "vehicle_id": f"V{index}",
        "garage_no": f"Г-{index}",
        "make": "Тест",
        "model": None,
        "vehicle_type": "грузовой автомобиль",
        "engine_model": engine,
        "fuel": "дизель",
        "sessions": [],
    }
    for index, engine in enumerate(
        ["ЯМЗ-236М2", "ЯМЗ-536", "ЗМЗ-40904.10", "ЗМЗ-40905.10", "ЗМЗ-5234.10"], start=1
    )
]
(_tmp / "vehicles.json").write_text(json.dumps({"vehicles": _FLEET}), encoding="utf-8")

VALID_ENV = {
    "MOCK_DIR": str(_tmp / "mock"),
    "MOCK_ML_URL": "http://127.0.0.1:8001",
    "MOCK_TOIR_URL": "http://127.0.0.1:8002",
    "VEHICLES_PATH": str(_tmp / "vehicles.json"),
    "MANUALS_SOURCE_DIR": str(_tmp / "manuals"),
    "OPENROUTER_API_KEY": "",
    "LLM_MODEL": "anthropic/claude-haiku-4.5",
    "LLM_FALLBACK_MODEL": "google/gemini-2.5-flash",
    "LLM_TIMEOUT": "60",
    "DATABASE_URL": f"sqlite:///{_tmp / 'test.db'}",
    "ACCESS_CODE": "demo",
    "CHIEF_ACCESS_CODE": "demo-chief",
    "SUBSCRIPTION_LIMIT_USD": "1.00",
    "DEMO_MODE": "true",
    "LOG_LEVEL": "INFO",
    "LOG_FORMAT": "json",
}
# Настоящий ключ нужен только живой проверке кэша; остальные тесты работают с пустым
LIVE_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
os.environ.update(VALID_ENV)


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def open_access():
    """Прочие тесты ходят в API как главный механик; доступ проверяют тесты с `strict_access`."""
    from app.access.guard import require_access
    from app.access.tokens import Role
    from app.main import app

    app.dependency_overrides[require_access] = lambda: Role.CHIEF
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def strict_access(open_access):
    """Настоящая проверка доступа; клиент ходит по https, иначе Secure-cookie не вернётся."""
    from fastapi.testclient import TestClient

    from app.main import app

    app.dependency_overrides.clear()
    return TestClient(app, base_url="https://testserver")
