import pytest

from app.access.tokens import COOKIE_NAME
from app.library.service import DocumentNotFound


class EmptyLibrary:
    """Библиотека без документов: доступ проверяется до неё, ответы — 200 и 404."""

    def documents(self):
        return []

    def document_file(self, document_id):
        return None

    def archive(self, document_id):
        raise DocumentNotFound


@pytest.fixture(autouse=True)
def empty_library(strict_access):
    app = strict_access.app
    app.state.library = EmptyLibrary()
    yield
    del app.state.library


LIBRARY_WRITES = [
    ("post", "/api/library/documents"),
    ("post", "/api/library/documents/D1/archive"),
    ("delete", "/api/library/documents/D1"),
]


MECHANIC_PATHS = [
    ("get", "/api/vehicles"),
    ("post", "/api/sessions"),
    ("get", "/api/vehicles/M333YK47/history"),
    ("post", "/api/sessions/DS-000001/complete"),
    ("post", "/api/sessions/DS-000001/stand-photo"),
    ("get", "/api/demo"),
    ("put", "/api/demo"),
    ("get", "/api/vehicles/M333YK47/demo-checks"),
    ("post", "/api/vehicles/M333YK47/reset-progress"),
]


def login(client, code):
    assert client.post("/api/auth/login", json={"code": code}).status_code == 204


def test_health_and_auth_paths_are_open(strict_access):
    assert strict_access.get("/api/health").status_code == 200
    assert strict_access.post("/api/auth/login", json={"code": "x"}).status_code == 401
    assert strict_access.post("/api/auth/logout").status_code == 204


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/library/documents"),
        ("get", "/api/library/uploads/U1"),
        ("get", "/api/documents/D1/file"),
        ("get", "/api/figures/F1"),
        ("post", "/api/sessions/DS-000001/agent/stream"),
        ("post", "/api/plate/recognize"),
        *MECHANIC_PATHS,
        *LIBRARY_WRITES,
    ],
)
def test_other_paths_need_cookie(strict_access, method, path):
    assert getattr(strict_access, method)(path).status_code == 401


def test_broken_cookie_is_401(strict_access):
    strict_access.cookies.set(COOKIE_NAME, "garbage.garbage")

    assert strict_access.get("/api/library/documents").status_code == 401


@pytest.mark.parametrize(("method", "path"), LIBRARY_WRITES)
def test_library_writes_are_forbidden_for_mechanic(strict_access, method, path):
    login(strict_access, "demo")

    assert getattr(strict_access, method)(path).status_code == 403


def test_mechanic_reads_documents_and_pdf(strict_access):
    login(strict_access, "demo")

    assert strict_access.get("/api/documents/D1/file").status_code == 404
    assert strict_access.get("/api/library/documents").status_code == 200


def test_chief_code_raises_role_without_logout(strict_access):
    login(strict_access, "demo")
    assert strict_access.post("/api/library/documents/D1/archive").status_code == 403

    login(strict_access, "demo-chief")

    assert strict_access.get("/api/auth/me").json() == {"role": "chief"}
    assert strict_access.post("/api/library/documents/D1/archive").status_code == 404


def test_mechanic_paths_need_no_chief_role():
    from app.access.guard import require_chief
    from app.mechanic.api import router

    for route in router.routes:
        assert all(d.call is not require_chief for d in route.dependant.dependencies), route.path
