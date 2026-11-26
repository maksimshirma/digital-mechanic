import re
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.config.paths import PROJECT_ROOT
from app.db.bootstrap import prepare_database
from app.db.models import Photo, PhotoKind
from app.db.photos import UPLOADS_DIR, photo_file, save_photo
from app.db.sessions import SessionClosedError, complete_session, create_session


@pytest.fixture
def db(tmp_path):
    engine, factory = prepare_database(f"sqlite:///{tmp_path / 'photos.db'}", Decimal("1"))
    with factory() as session:
        yield session
    engine.dispose()


@pytest.fixture
def uploads(tmp_path):
    return tmp_path / "uploads"


@pytest.fixture
def session(db):
    return create_session(db, "M333YK47")


def test_default_uploads_dir_is_data_uploads():
    assert UPLOADS_DIR == PROJECT_ROOT / "data" / "uploads"


def test_file_is_saved_under_session_folder_with_uuid_and_original_extension(db, session, uploads):
    photo = save_photo(db, session, PhotoKind.STAND, b"jpeg-bytes", "IMG_0001.JPG", uploads)

    file = photo_file(photo, uploads)
    assert file.parent == uploads / "DS-000001"
    assert re.fullmatch(r"[0-9a-f-]{36}\.jpg", file.name)
    assert file.read_bytes() == b"jpeg-bytes"


def test_database_keeps_relative_path_and_kind(db, session, uploads):
    stand = save_photo(db, session, PhotoKind.STAND, b"a", "a.png", uploads)
    chat = save_photo(db, session, PhotoKind.CHAT, b"b", "b.webp", uploads)

    db.expire_all()
    rows = db.scalars(select(Photo).order_by(Photo.id)).all()
    assert [row.kind for row in rows] == [PhotoKind.STAND, PhotoKind.CHAT]
    assert rows[0].path == stand.path
    assert rows[0].path.startswith("DS-000001/") and rows[0].path.endswith(".png")
    assert rows[1].path.endswith(".webp")
    assert chat.session_id == session.id


def test_two_photos_get_different_files(db, session, uploads):
    first = save_photo(db, session, PhotoKind.CHAT, b"1", "x.jpg", uploads)
    second = save_photo(db, session, PhotoKind.CHAT, b"2", "x.jpg", uploads)

    assert first.path != second.path
    assert photo_file(first, uploads).read_bytes() == b"1"


@pytest.mark.parametrize("filename", ["noextension", "evil.", "x.tar.gz/../../etc", "x.ту"])
def test_unsafe_or_missing_extension_is_dropped_and_file_stays_in_session_folder(
    db, session, uploads, filename
):
    photo = save_photo(db, session, PhotoKind.CHAT, b"x", filename, uploads)

    file = photo_file(photo, uploads).resolve()
    assert file.parent == (uploads / "DS-000001").resolve()
    assert file.is_file()


def test_photo_in_completed_session_is_rejected_without_file_or_row(db, session, uploads):
    complete_session(db, session)

    with pytest.raises(SessionClosedError):
        save_photo(db, session, PhotoKind.STAND, b"x", "a.jpg", uploads)

    assert not uploads.exists()
    assert db.scalar(select(func.count()).select_from(Photo)) == 0
