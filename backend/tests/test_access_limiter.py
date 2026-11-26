import pytest

from app.access.limiter import LoginLimiter


@pytest.fixture
def limiter_state(strict_access):
    app = strict_access.app
    original = app.state.login_limiter
    now = [1000.0]
    app.state.login_limiter = LoginLimiter(clock=lambda: now[0])
    yield strict_access, now
    app.state.login_limiter = original


def attempt(client, code="bad", ip=None):
    headers = {"X-Forwarded-For": ip} if ip else {}
    return client.post("/api/auth/login", json={"code": code}, headers=headers)


def test_sixth_failure_is_rejected_with_retry_after(limiter_state):
    client, _ = limiter_state

    assert [attempt(client).status_code for _ in range(5)] == [401] * 5
    response = attempt(client)

    assert response.status_code == 429
    assert 1 <= int(response.headers["Retry-After"]) <= 60


def test_rejected_attempt_does_not_check_the_code(limiter_state):
    client, _ = limiter_state
    for _ in range(5):
        attempt(client)

    response = attempt(client, code="demo")

    assert response.status_code == 429
    assert "set-cookie" not in response.headers


def test_window_is_sliding(limiter_state):
    client, now = limiter_state
    for _ in range(5):
        attempt(client)
    now[0] += 61

    assert attempt(client, code="demo").status_code == 204


def test_success_does_not_reset_counter(limiter_state):
    client, _ = limiter_state
    for _ in range(4):
        attempt(client)
    assert attempt(client, code="demo").status_code == 204
    assert attempt(client).status_code == 401

    assert attempt(client).status_code == 429


def test_counter_is_per_ip_from_forwarded_for(limiter_state):
    client, _ = limiter_state
    for _ in range(5):
        attempt(client, ip="10.0.0.1, 172.16.0.1")

    assert attempt(client, ip="10.0.0.1").status_code == 429
    assert attempt(client, ip="10.0.0.2").status_code == 401
    # Без заголовка — адрес соединения, он отдельный счётчик
    assert attempt(client).status_code == 401
