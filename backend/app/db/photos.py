import re
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.config.paths import PROJECT_ROOT
from app.db.models import DiagnosticSession, Photo, PhotoKind
from app.db.sessions import require_active

UPLOADS_DIR = PROJECT_ROOT / "data" / "uploads"

_EXTENSION = re.compile(r"\.[a-z0-9]{1,8}")


def _extension(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return suffix if _EXTENSION.fullmatch(suffix) else ""


def photo_file(photo: Photo, uploads_dir: Path = UPLOADS_DIR) -> Path:
    return uploads_dir / photo.path


def save_photo(
    db: Session,
    session: DiagnosticSession,
    kind: PhotoKind,
    content: bytes,
    filename: str,
    uploads_dir: Path = UPLOADS_DIR,
) -> Photo:
    """Фото стенда или из чата: файл `<uploads>/<id сессии>/<uuid>.<ext>`, в базе путь и тип.

    Путь в базе считается от папки загрузок. Фото госномера не хранится.
    """
    require_active(session)
    relative = Path(session.public_id) / f"{uuid.uuid4()}{_extension(filename)}"
    target = uploads_dir / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    photo = Photo(session_id=session.id, kind=kind, path=relative.as_posix())
    db.add(photo)
    try:
        db.commit()
    except Exception:
        db.rollback()
        target.unlink(missing_ok=True)
        raise
    return photo
