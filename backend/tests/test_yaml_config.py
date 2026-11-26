from pathlib import Path

import pytest

from app.config.errors import ConfigError
from app.config.external_services import ExternalServices
from app.config.loader import CONFIG_DIR, load_config

VALID_EXTERNAL_SERVICES = """
ml: {timeout_s: 10, retries: 2, retry_delay_s: 1}
toir: {timeout_s: 5, retries: 2, retry_delay_s: 1}
"""

SCHEMAS = {"external-services.yaml": ExternalServices}


def write(config_dir: Path, text: str) -> Path:
    (config_dir / "external-services.yaml").write_text(text, encoding="utf-8")
    return config_dir


def load(config_dir: Path):
    return load_config(config_dir=config_dir, schemas=SCHEMAS, _env_file=None)


def errors_of(config_dir: Path) -> list[str]:
    with pytest.raises(ConfigError) as error:
        load(config_dir)
    return error.value.lines


def test_repository_config_is_valid():
    config = load_config(config_dir=CONFIG_DIR, _env_file=None)

    services = config.file("external-services.yaml", ExternalServices)
    assert (services.ml.timeout_s, services.ml.retries, services.ml.retry_delay_s) == (10, 2, 1)
    assert (services.toir.timeout_s, services.toir.retries, services.toir.retry_delay_s) == (
        5,
        2,
        1,
    )


def test_invalid_value_reports_file_and_field(tmp_path):
    write(tmp_path, VALID_EXTERNAL_SERVICES.replace("timeout_s: 10", "timeout_s: 0"))

    assert errors_of(tmp_path) == [
        "config/external-services.yaml: ml.timeout_s — Input should be greater than 0"
    ]


def test_unknown_key_is_an_error(tmp_path):
    write(tmp_path, VALID_EXTERNAL_SERVICES + "extra_key: 1\n")

    [line] = errors_of(tmp_path)
    assert line.startswith("config/external-services.yaml: extra_key — ")


def test_missing_field_is_reported(tmp_path):
    write(tmp_path, "ml: {timeout_s: 10, retries: 2, retry_delay_s: 1}\n")

    assert errors_of(tmp_path) == ["config/external-services.yaml: toir — не задано"]


def test_missing_file_is_an_error(tmp_path):
    assert errors_of(tmp_path) == ["config/external-services.yaml — файл не найден"]


def test_broken_yaml_reports_line(tmp_path):
    write(tmp_path, "ml: [unclosed\n")

    [line] = errors_of(tmp_path)
    assert line.startswith("config/external-services.yaml: строка ")


def test_env_and_yaml_errors_are_reported_together(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_MODEL")
    write(tmp_path, VALID_EXTERNAL_SERVICES.replace("retries: 2", "retries: -1", 1))

    lines = errors_of(tmp_path)

    assert ".env: LLM_MODEL — не задано" in lines
    assert any(line.startswith("config/external-services.yaml: ml.retries") for line in lines)
