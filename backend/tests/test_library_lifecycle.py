import io
from decimal import Decimal

import pytest

from app.config.manuals import ManualsConfig
from app.db.models import DiagnosticSession, Document, DocumentCitation, DocumentStatus, Subscriber
from app.library.service import DocumentInUse
from tests.library_fixtures import make_library
from tests.pdf_fixtures import make_pdf


def _uploaded(tmp_path, library, name="Manual A", text="pumps and torque"):
    content = make_pdf(tmp_path / f"{name}.pdf", [text]).read_bytes()
    document_id = library.upload(io.BytesIO(content), name, ["ЯМЗ-236М2"])
    library.wait_idle()
    return document_id


def test_archived_document_is_not_found_by_search_but_file_stays(tmp_path):
    library, store, dirs, factory, _ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    assert store.search_words("torque", 3)
    library.archive(document_id)
    assert store.search_words("torque", 3) == []
    with factory() as db:
        document = db.get(Document, document_id)
        assert document.archived and (dirs.root / document.file_path).is_file()
    library.stop()


def test_document_without_citations_is_deleted_completely(tmp_path):
    library, store, dirs, factory, _ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    with factory() as db:
        path = dirs.root / db.get(Document, document_id).file_path
    library.delete(document_id)
    assert not path.exists() and not store.has_document(document_id)
    with factory() as db:
        assert db.get(Document, document_id) is None
    library.stop()


def test_cited_document_can_only_be_archived(tmp_path):
    library, store, _, factory, _ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    with factory() as db:
        db.add(Subscriber(id="default", limit_usd=Decimal("1.00")))
        db.flush()
        db.add(DiagnosticSession(id=1, vehicle_id="V1", subscriber_id="default"))
        db.flush()
        db.add(DocumentCitation(document_id=document_id, session_id=1))
        db.commit()
    with pytest.raises(DocumentInUse):
        library.delete(document_id)
    library.archive(document_id)
    assert store.has_document(document_id)
    library.stop()


def test_starter_document_can_only_be_archived(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    make_pdf(source / "a.pdf", ["manual a"])
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": "a.pdf", "title": "A", "engine_models": ["ЯМЗ-236М2"]}]}
    )
    library, store, _, factory, _ = make_library(tmp_path)
    library.start_starter(manuals, source)
    library.wait_idle()
    (document,) = library.documents()
    with pytest.raises(DocumentInUse):
        library.delete(document.id)
    library.stop()


def test_purge_removes_interrupted_uploads_but_not_starter(tmp_path):
    library, store, dirs, factory, _ = make_library(tmp_path)
    ready_id = _uploaded(tmp_path, library, name="Ready")
    stuck = dirs.uploads / "documents" / "stuck.pdf"
    stuck.write_bytes(b"%PDF-")
    with factory() as db:
        db.add_all(
            [
                Document(
                    id="stuck",
                    title="Stuck",
                    file_path="uploads/documents/stuck.pdf",
                    engine_models=["ЯМЗ-236М2"],
                    file_hash="h1",
                    status=DocumentStatus.PROCESSING,
                ),
                Document(
                    id="starter",
                    title="S",
                    file_path="manuals/s.pdf",
                    engine_models=["ЯМЗ-236М2"],
                    file_hash="h2",
                    status=DocumentStatus.PROCESSING,
                    is_starter=True,
                ),
            ]
        )
        db.commit()
    assert library.purge_interrupted() == 1
    assert not stuck.exists()
    assert {d.id for d in library.documents()} == {ready_id, "starter"}
    library.stop()


def test_api_archive_and_delete(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import app

    library, *_ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    with TestClient(app) as client:
        client.app.state.library = library
        assert client.post(f"/api/library/documents/{document_id}/archive").status_code == 204
        assert client.delete(f"/api/library/documents/{document_id}").status_code == 204
        assert client.delete(f"/api/library/documents/{document_id}").status_code == 404
    library.stop()


def test_searchable_documents_are_ready_unarchived_and_of_the_engine(tmp_path):
    library, _, _, _, _ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)

    assert library.searchable_documents("ЯМЗ-236М2") == {document_id: "Manual A"}
    assert library.searchable_documents("ЗМЗ-5234.10") == {}
    library.archive(document_id)
    assert library.searchable_documents("ЯМЗ-236М2") == {}
    library.stop()


def test_restore_returns_archived_document_to_search(tmp_path):
    library, store, _, _, _ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    library.archive(document_id)

    library.restore(document_id)

    assert library.searchable_documents("ЯМЗ-236М2") == {document_id: "Manual A"}
    assert not any(d.archived for d in library.documents())
    assert document_id not in store._archived
    library.stop()


def test_api_restore_pages_and_roles(tmp_path):
    from fastapi.testclient import TestClient

    from app.access.guard import require_access
    from app.access.tokens import Role
    from app.main import app

    library, *_ = make_library(tmp_path)
    document_id = _uploaded(tmp_path, library)
    with TestClient(app) as client:
        client.app.state.library = library
        (listed,) = client.get("/api/library/documents").json()
        assert listed["pages"] == 1
        assert client.post(f"/api/library/documents/{document_id}/archive").status_code == 204
        assert client.post(f"/api/library/documents/{document_id}/restore").status_code == 204
        assert client.get("/api/library/documents").json()[0]["archived"] is False
        assert client.post("/api/library/documents/nope/restore").status_code == 404
        app.dependency_overrides[require_access] = lambda: Role.MECHANIC
        assert client.post(f"/api/library/documents/{document_id}/restore").status_code == 403
    library.stop()
