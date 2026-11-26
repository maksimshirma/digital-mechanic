import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.config.errors import ConfigError
from app.config.paths import PROJECT_ROOT
from app.config.settings import load_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]


def load_without_env_file():
    return load_settings(_env_file=None)


def test_valid_env_loads():
    settings = load_without_env_file()

    assert settings.demo_mode is True
    assert settings.log_format == "json"


def test_missing_variable_is_reported(monkeypatch):
    monkeypatch.delenv("LLM_MODEL")

    with pytest.raises(ConfigError) as error:
        load_without_env_file()

    assert ".env: LLM_MODEL — не задано" in error.value.lines


def test_all_errors_are_reported_at_once(monkeypatch):
    monkeypatch.delenv("LLM_MODEL")
    monkeypatch.setenv("MOCK_ML_URL", "not-a-url")
    monkeypatch.setenv("SUBSCRIPTION_LIMIT_USD", "0")

    with pytest.raises(ConfigError) as error:
        load_without_env_file()

    fields = {line.split(" — ")[0] for line in error.value.lines}
    assert {".env: LLM_MODEL", ".env: MOCK_ML_URL", ".env: SUBSCRIPTION_LIMIT_USD"} <= fields


def test_empty_openrouter_key_is_allowed(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")

    assert load_without_env_file().openrouter_api_key.get_secret_value() == ""


def test_missing_path_is_reported(monkeypatch, tmp_path):
    monkeypatch.setenv("VEHICLES_PATH", str(tmp_path / "nope.json"))

    with pytest.raises(ConfigError) as error:
        load_without_env_file()

    assert any(
        line.startswith(".env: VEHICLES_PATH — файл не найден") for line in error.value.lines
    )


def test_relative_paths_are_resolved_from_project_root(monkeypatch):
    monkeypatch.setenv("MOCK_DIR", "backend")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./data/test.db")

    settings = load_without_env_file()

    assert settings.mock_dir == PROJECT_ROOT / "backend"
    assert settings.database_url == f"sqlite:///{PROJECT_ROOT / 'data' / 'test.db'}"


def test_startup_exits_with_code_1_without_traceback():
    env = {**os.environ, "LLM_MODEL": ""}

    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 1
    assert ".env: LLM_MODEL" in result.stderr
    assert "Traceback" not in result.stderr


def test_llm_defaults_and_overrides(monkeypatch):
    monkeypatch.delenv("LLM_TIMEOUT")
    settings = load_without_env_file()
    assert settings.llm_timeout == 60
    assert settings.llm_fallback_model == "google/gemini-2.5-flash"

    monkeypatch.setenv("LLM_MODEL", "other/model")
    monkeypatch.setenv("LLM_TIMEOUT", "12.5")
    settings = load_without_env_file()
    assert settings.llm_model == "other/model"
    assert settings.llm_timeout == 12.5


@pytest.mark.parametrize(
    ("name", "value"),
    [("LLM_FALLBACK_MODEL", ""), ("LLM_TIMEOUT", "быстро"), ("LLM_TIMEOUT", "0")],
)
def test_bad_llm_values_stop_startup(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ConfigError) as error:
        load_without_env_file()

    assert any(line.startswith(f".env: {name} — ") for line in error.value.lines)


def test_env_example_has_llm_variables():
    text = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")

    assert "LLM_FALLBACK_MODEL=" in text
    assert "LLM_TIMEOUT=" in text
