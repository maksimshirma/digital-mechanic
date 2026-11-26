import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.logging_setup import (
    JsonFormatter,
    RequestIdFilter,
    TextFormatter,
    configure_logging,
)
from app.main import app

client = TestClient(app)


def request_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "app.request"]


def test_request_is_logged_with_method_path_status_duration(caplog):
    caplog.set_level(logging.DEBUG, logger="app.request")

    response = client.get("/api/missing")

    [record] = request_records(caplog)
    assert record.levelno == logging.INFO
    assert (record.method, record.path, record.status) == ("GET", "/api/missing", 404)
    assert record.duration_ms >= 0
    assert record.request_id == response.headers["X-Request-ID"]


def test_health_is_logged_at_debug(caplog):
    caplog.set_level(logging.DEBUG, logger="app.request")

    client.get("/api/health")

    [record] = request_records(caplog)
    assert record.levelno == logging.DEBUG


def test_request_id_is_taken_from_header():
    response = client.get("/api/health", headers={"X-Request-ID": "abc-123"})

    assert response.headers["X-Request-ID"] == "abc-123"


def test_request_id_is_generated_when_missing():
    first = client.get("/api/health").headers["X-Request-ID"]
    second = client.get("/api/health").headers["X-Request-ID"]

    assert first and second and first != second


def make_record() -> logging.LogRecord:
    record = logging.LogRecord("app.request", logging.INFO, __file__, 1, "GET / 200", None, None)
    record.method, record.path, record.status, record.duration_ms = "GET", "/", 200, 1.5
    RequestIdFilter().filter(record)
    return record


def test_json_format_has_required_fields():
    entry = json.loads(JsonFormatter().format(make_record()))

    assert {"ts", "level", "logger", "msg", "request_id"} <= entry.keys()
    assert entry["method"] == "GET" and entry["status"] == 200


def test_text_format_is_human_readable():
    line = TextFormatter().format(make_record())

    assert "INFO" in line and "app.request" in line and "GET / 200" in line
    assert not line.startswith("{")


@pytest.mark.parametrize(
    ("log_format", "formatter"), [("json", JsonFormatter), ("text", TextFormatter)]
)
def test_log_format_env_selects_formatter(monkeypatch, log_format, formatter):
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers, root.level
    monkeypatch.setenv("LOG_FORMAT", log_format)
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    try:
        configure_logging()

        assert isinstance(root.handlers[0].formatter, formatter)
        assert root.level == logging.WARNING
    finally:
        root.handlers, root.level = saved_handlers, saved_level
