import base64
import json

import pytest

from app.access.tokens import COOKIE_MAX_AGE_S, COOKIE_NAME, AccessCodes, Role
from app.config.errors import ConfigError
from app.config.settings import load_settings


def login(client, code):
    return client.post("/api/auth/login", json={"code": code})


def test_mechanic_code_gives_mechanic_role(strict_access):
    response = login(strict_access, "demo")

    assert response.status_code == 204
    assert strict_access.get("/api/auth/me").json() == {"role": "mechanic"}


def test_chief_code_gives_chief_role(strict_access):
    login(strict_access, "demo-chief")

    assert strict_access.get("/api/auth/me").json() == {"role": "chief"}


def test_wrong_code_is_rejected_without_cookie(strict_access):
    response = login(strict_access, "nope")

    assert response.status_code == 401
    assert COOKIE_NAME not in response.cookies


def test_cookie_is_http_only_secure_for_seven_days(strict_access):
    header = login(strict_access, "demo").headers["set-cookie"]

    assert "HttpOnly" in header
    assert "Secure" in header
    assert f"Max-Age={COOKIE_MAX_AGE_S}" in header and COOKIE_MAX_AGE_S == 7 * 24 * 3600


def test_cookie_carries_role_and_issue_time_without_server_state():
    codes = AccessCodes("a", "b", clock=lambda: 1000.0)

    token = codes.issue(Role.CHIEF)

    payload = json.loads(base64.urlsafe_b64decode(token.split(".")[0]))
    assert payload == {"role": "chief", "issued_at": 1000}
    assert codes.verify(token) is Role.CHIEF


def test_tampered_cookie_is_invalid():
    codes = AccessCodes("a", "b")
    body, signature = codes.issue(Role.MECHANIC).split(".")

    assert codes.verify(f"{body}.{'0' * len(signature)}") is None
    assert codes.verify("garbage") is None
    assert codes.verify(None) is None


def test_cookie_expires_after_seven_days():
    now = [0.0]
    codes = AccessCodes("a", "b", clock=lambda: now[0])
    token = codes.issue(Role.MECHANIC)

    now[0] = COOKIE_MAX_AGE_S - 1
    assert codes.verify(token) is Role.MECHANIC
    now[0] = COOKIE_MAX_AGE_S + 1
    assert codes.verify(token) is None


def test_code_change_invalidates_old_cookie():
    token = AccessCodes("a", "b").issue(Role.MECHANIC)

    assert AccessCodes("a2", "b").verify(token) is None
    assert AccessCodes("a", "b2").verify(token) is None
    assert AccessCodes("a", "b").verify(token) is Role.MECHANIC


def test_old_cookie_gives_401_after_code_change(strict_access):
    login(strict_access, "demo")
    original = strict_access.app.state.access
    strict_access.app.state.access = AccessCodes("changed", "demo-chief")
    try:
        response = strict_access.get("/api/auth/me")
    finally:
        strict_access.app.state.access = original

    assert response.status_code == 401


def test_logout_clears_cookie_and_requests_get_401(strict_access):
    login(strict_access, "demo")

    response = strict_access.post("/api/auth/logout")

    assert response.status_code == 204
    assert strict_access.get("/api/auth/me").status_code == 401


def test_equal_codes_stop_startup(monkeypatch):
    monkeypatch.setenv("CHIEF_ACCESS_CODE", "demo")

    with pytest.raises(ConfigError) as error:
        load_settings(_env_file=None)

    assert ".env: CHIEF_ACCESS_CODE — должен отличаться от ACCESS_CODE" in error.value.lines
