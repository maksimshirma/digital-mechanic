import io

from fastapi.testclient import TestClient

from app.main import app
from app.rag.parsing import parse_document
from tests.library_fixtures import make_library
from tests.pdf_fixtures import make_figure_pdf


def test_pdf_and_figure_are_served_archived_too(tmp_path):
    source = make_figure_pdf(tmp_path / "a.pdf", [(200, "Fig. 1 Block")], text="engine block")
    library, store, dirs, *_ = make_library(tmp_path)
    document_id = library.upload(io.BytesIO(source.read_bytes()), "Manual A", ["ЯМЗ-236М2"])
    library.wait_idle()
    (figure,) = parse_document(
        source, document_id, ("ЯМЗ-236М2",), dirs.figures / document_id
    ).figures
    with TestClient(app) as client:
        client.app.state.library = library
        response = client.get(f"/api/documents/{document_id}/file")
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.headers["content-disposition"].startswith("inline")
        assert response.content.startswith(b"%PDF-")

        library.archive(document_id)
        assert client.get(f"/api/documents/{document_id}/file").status_code == 200

        figure = client.get(f"/api/figures/{figure.id}")
        assert figure.status_code == 200 and figure.headers["content-type"] == "image/png"
    library.stop()


def test_missing_document_and_figure_give_404(tmp_path):
    library, *_ = make_library(tmp_path)
    with TestClient(app) as client:
        client.app.state.library = library
        assert client.get("/api/documents/nope/file").status_code == 404
        assert client.get("/api/figures/nope~nope").status_code == 404
        assert client.get("/api/figures/..%2F..~x").status_code == 404
    library.stop()
