from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.db.bootstrap import prepare_database
from app.db.citations import record_citations
from app.db.models import Document, DocumentCitation, DocumentStatus
from app.db.sessions import create_session
from app.library.service import DocumentInUse, DocumentLibrary
from app.rag.starter import DataDirs
from app.rag.store import NumpyBm25Store
from tests.library_fixtures import FLEET, FakeEmbedder


@pytest.fixture
def env(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'cit.db'}", Decimal("1"))
    dirs = DataDirs(tmp_path / "data")
    library = DocumentLibrary(factory, NumpyBm25Store(dirs.index), FakeEmbedder(), dirs, FLEET)
    library.start()
    with factory() as db:
        for number, (title, archived) in enumerate(
            [("ЯМЗ-236М2", False), ("ЗМЗ-5234.10", False), ("Старое руководство", True)]
        ):
            db.add(
                Document(
                    id=f"doc-{number}",
                    title=title,
                    file_path=f"uploads/documents/{number}.pdf",
                    engine_models=["ЯМЗ-236М2"],
                    file_hash=f"hash-{number}",
                    status=DocumentStatus.READY,
                    archived=archived,
                )
            )
        db.commit()
        session = create_session(db, "M333YK47")
        yield library, db, session.id
    library.stop()
    engine.dispose()


def cited(db, session_id) -> set[str]:
    return set(
        db.scalars(
            select(DocumentCitation.document_id).where(DocumentCitation.session_id == session_id)
        )
    )


def test_documents_are_found_by_title_and_recorded(env):
    _library, db, session_id = env

    missing = record_citations(db, session_id, ["ЯМЗ-236М2", "ЗМЗ-5234.10"])

    assert missing == []
    assert cited(db, session_id) == {"doc-0", "doc-1"}


def test_title_match_ignores_case_and_extra_spaces(env):
    _library, db, session_id = env

    record_citations(db, session_id, ["  ямз-236м2 "])

    assert cited(db, session_id) == {"doc-0"}


def test_repeat_recording_does_not_duplicate(env):
    _library, db, session_id = env

    record_citations(db, session_id, ["ЯМЗ-236М2"])
    record_citations(db, session_id, ["ЯМЗ-236М2", "ЯМЗ-236М2"])

    assert db.scalar(select(func.count()).select_from(DocumentCitation)) == 1


def test_unknown_document_is_not_recorded_and_does_not_fail(env):
    _library, db, session_id = env

    missing = record_citations(db, session_id, ["ЯМЗ-236М2", "Нет такого"])

    assert missing == ["Нет такого"]
    assert cited(db, session_id) == {"doc-0"}


def test_archived_document_is_recorded_too(env):
    _library, db, session_id = env

    assert record_citations(db, session_id, ["Старое руководство"]) == []
    assert cited(db, session_id) == {"doc-2"}


def test_no_titles_writes_nothing(env):
    _library, db, session_id = env

    assert record_citations(db, session_id, []) == []
    assert db.scalar(select(func.count()).select_from(DocumentCitation)) == 0


def test_cited_document_can_only_be_archived_not_deleted(env):
    library, db, session_id = env
    record_citations(db, session_id, ["ЯМЗ-236М2"])

    with pytest.raises(DocumentInUse):
        library.delete("doc-0")
    library.archive("doc-0")

    db.expire_all()
    assert db.get(Document, "doc-0").archived is True
