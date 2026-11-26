import io

import pytest

from app.db.models import Document, DocumentStatus
from app.library.service import UploadRejected
from tests.library_fixtures import FakeEmbedder, make_library
from tests.pdf_fixtures import make_pdf


@pytest.fixture
def pdf_bytes(tmp_path):
    return make_pdf(tmp_path / "src.pdf", ["torque wrench pumps manual"]).read_bytes()


def _upload(library, content, title="Manual A", models=("ЯМЗ-236М2",)):
    return library.upload(io.BytesIO(content), title, list(models))


def test_upload_reaches_ready_and_is_found_by_search(tmp_path, pdf_bytes):
    library, store, dirs, factory, _ = make_library(tmp_path)
    document_id = _upload(library, pdf_bytes)
    library.wait_idle()
    assert library.outcome(document_id).status == "ready"
    with factory() as db:
        document = db.get(Document, document_id)
        assert document.status is DocumentStatus.READY
        assert document.engine_models == ["ЯМЗ-236М2"]
        assert (dirs.root / document.file_path).is_file()
    assert [h.chunk.document_id for h in store.search_words("torque", 3)] == [document_id]
    library.stop()


def test_failed_indexing_leaves_no_record_no_file_reason_visible(tmp_path, pdf_bytes):
    library, store, dirs, factory, _ = make_library(tmp_path, embedder=FakeEmbedder(RuntimeError()))
    document_id = _upload(library, pdf_bytes)
    library.wait_idle()
    outcome = library.outcome(document_id)
    assert outcome.status == "failed" and outcome.reason
    with factory() as db:
        assert db.get(Document, document_id) is None
    assert list((dirs.uploads / "documents").glob("*")) == []
    assert not store.has_document(document_id)
    library.stop()


def test_pdf_without_text_layer_fails_with_reason(tmp_path):
    library, _, _, factory, _ = make_library(tmp_path)
    blank = make_pdf(tmp_path / "blank.pdf", ["", ""]).read_bytes()
    document_id = _upload(library, blank)
    library.wait_idle()
    assert library.outcome(document_id).reason == "нет текстового слоя"
    library.stop()


def test_duplicate_title_or_file_is_rejected_with_existing_title(tmp_path, pdf_bytes):
    library, *_ = make_library(tmp_path)
    _upload(library, pdf_bytes, title="Manual A")
    library.wait_idle()
    with pytest.raises(UploadRejected, match="Manual A") as same_title:
        _upload(library, pdf_bytes + b"x", title="  manual   a ")
    assert same_title.value.status_code == 409
    with pytest.raises(UploadRejected, match="Manual A"):
        _upload(library, pdf_bytes, title="Other name")
    library.stop()


def test_not_pdf_oversized_and_bad_fields_are_rejected(tmp_path, pdf_bytes):
    library, _, dirs, *_ = make_library(tmp_path, max_bytes=len(pdf_bytes) - 1)
    with pytest.raises(UploadRejected, match="PDF"):
        _upload(library, b"just text, not a pdf")
    with pytest.raises(UploadRejected, match="150|больше") as big:
        _upload(library, pdf_bytes)
    assert big.value.status_code == 413
    with pytest.raises(UploadRejected, match="модель"):
        _upload(library, pdf_bytes, models=())
    with pytest.raises(UploadRejected, match="Модели нет в парке"):
        _upload(library, pdf_bytes, models=("Нет-1",))
    assert list((dirs.uploads / "documents").glob("*")) == []
    library.stop()
