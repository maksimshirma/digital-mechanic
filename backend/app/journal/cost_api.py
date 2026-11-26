from fastapi import APIRouter, Depends, Request

from app.access.guard import require_chief
from app.journal.metrics import load_journals, summarize

router = APIRouter(prefix="/cost", tags=["cost"])


@router.get("/summary", dependencies=[Depends(require_chief)])
def cost_summary(request: Request) -> dict:
    """Средняя цена сессии и ответа агента и доля кэша по всем сессиям с журналом."""
    with request.app.state.session_factory() as db:
        summary = summarize(load_journals(db))
    return {
        "sessions": summary.sessions,
        "answers": summary.answers,
        "avg_session_cost": float(summary.avg_session_cost),
        "avg_answer_cost": float(summary.avg_answer_cost),
        "cached_share": summary.cached_share,
    }
