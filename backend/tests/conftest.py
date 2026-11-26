import os
import tempfile
from pathlib import Path

# Рабочая конфигурация для тестов: задаётся до импорта app.main и перекрывает .env
_tmp = Path(tempfile.mkdtemp(prefix="dm-test-"))
(_tmp / "mock").mkdir()
(_tmp / "manuals").mkdir()
(_tmp / "vehicles.json").write_text('{"vehicles": []}', encoding="utf-8")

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
