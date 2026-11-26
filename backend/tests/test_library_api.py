from fastapi.testclient import TestClient

from app.main import app
from tests.library_fixtures import make_library
from tests.pdf_fixtures import make_pdf


def test_upload_endpoint_and_status(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf", ["pumps manual text"])
    library, *_ = make_library(tmp_path)
    with TestClient(app) as client:
        client.app.state.library = library
        response = client.post(
            "/api/library/documents",
            files={"file": ("a.pdf", pdf.read_bytes(), "application/pdf")},
            data={"title": "Manual A", "engine_models": ["ЯМЗ-236М2"]},
        )
        assert response.status_code == 202
        document_id = response.json()["id"]
        library.wait_idle()
        assert client.get(f"/api/library/uploads/{document_id}").json()["status"] == "ready"
        (listed,) = client.get("/api/library/documents").json()
        assert listed["title"] == "Manual A" and listed["status"] == "ready"

        bad = client.post(
            "/api/library/documents",
            files={"file": ("a.txt", b"hello", "text/plain")},
            data={"title": "X", "engine_models": ["ЯМЗ-236М2"]},
        )
        assert bad.status_code == 422
    library.stop()
