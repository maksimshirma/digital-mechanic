from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document, DocumentCitation


def _normalize(title: str) -> str:
    return " ".join(title.split()).casefold()


def record_citations(db: Session, session_id: int, titles: Iterable[str]) -> list[str]:
    """Записывает документы, на которые сослались ответ или заявка, в цитаты сессии.

    Документ ищется по названию, как и дубли при загрузке; архивные находятся тоже: на них
    сослались, пока они были в поиске. Повторная запись той же пары ничего не меняет.
    Возвращает названия, которых в библиотеке нет, — цитата для них не пишется.
    """
    wanted = {_normalize(title): title for title in titles}
    if not wanted:
        return []
    documents = db.scalars(select(Document)).all()
    already = set(
        db.scalars(
            select(DocumentCitation.document_id).where(DocumentCitation.session_id == session_id)
        )
    )
    found: set[str] = set()
    for document in documents:
        key = _normalize(document.title)
        if key not in wanted:
            continue
        found.add(key)
        if document.id not in already:
            db.add(DocumentCitation(document_id=document.id, session_id=session_id))
            already.add(document.id)
    db.commit()
    return [title for key, title in wanted.items() if key not in found]
