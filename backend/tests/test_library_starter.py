from app.config.manuals import ManualsConfig
from app.db.models import Document, DocumentStatus
from tests.library_fixtures import make_library
from tests.pdf_fixtures import make_pdf

NAMES = ("a.pdf", "b.pdf", "c.pdf", "d.pdf", "e.pdf")


def _manuals(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for name in NAMES:
        make_pdf(source / name, [f"manual {name} about pumps"])
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": n, "title": n, "engine_models": ["ЯМЗ-236М2"]} for n in NAMES]}
    )
    return manuals, source


def _documents(factory):
    with factory() as db:
        return db.query(Document).all()


def test_first_run_has_five_ready_starter_documents(tmp_path):
    manuals, source = _manuals(tmp_path)
    library, store, _, factory, _ = make_library(tmp_path)
    library.start_starter(manuals, source)
    library.wait_idle()
    documents = _documents(factory)
    assert len(documents) == 5
    assert {d.status for d in documents} == {DocumentStatus.READY}
    assert all(d.is_starter and store.has_document(d.id) for d in documents)
    library.stop()


def test_second_run_does_not_duplicate_records(tmp_path):
    manuals, source = _manuals(tmp_path)
    library, _, _, factory, _ = make_library(tmp_path)
    library.start_starter(manuals, source)
    library.wait_idle()
    library.start_starter(manuals, source)
    library.wait_idle()
    assert len(_documents(factory)) == 5
    library.stop()


def test_interrupted_starter_record_is_completed_on_next_start(tmp_path):
    manuals, source = _manuals(tmp_path)
    library, store, _, factory, _ = make_library(tmp_path)
    library.start_starter(manuals, source)
    library.wait_idle()
    victim = _documents(factory)[0]
    store.remove_document(victim.id)
    with factory() as db:
        db.get(Document, victim.id).status = DocumentStatus.PROCESSING
        db.commit()
    library.start_starter(manuals, source)
    library.wait_idle()
    assert store.has_document(victim.id)
    assert {d.status for d in _documents(factory)} == {DocumentStatus.READY}
    library.stop()
