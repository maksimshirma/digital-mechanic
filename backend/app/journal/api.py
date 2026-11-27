from fastapi import APIRouter, Depends, HTTPException, Request

from app.access.guard import require_chief
from app.db.models import DiagnosticSession
from app.db.search import get_journal, parse_session_id
from app.journal.view import without_scenario

router = APIRouter(tags=["journal"])


@router.get("/sessions/{session_id}/journal", dependencies=[Depends(require_chief)])
def session_journal(session_id: str, request: Request) -> list[dict]:
    """Журнал сессии по id вида `DS-000001`: шаги, вызовы сервисов и тревоги по порядку."""
    number = parse_session_id(session_id)
    with request.app.state.session_factory() as db:
        if number is None or db.get(DiagnosticSession, number) is None:
            raise HTTPException(404, "сессия не найдена")
        return [
            {"position": step.position, **without_scenario(step.content)}
            for step in get_journal(db, number)
        ]
