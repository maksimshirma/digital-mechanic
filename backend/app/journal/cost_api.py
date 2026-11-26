from fastapi import APIRouter, Depends, HTTPException, Request

from app.journal.metrics import load_journals, summarize

router = APIRouter(prefix="/cost", tags=["cost"])


def chief_only(request: Request) -> None:
    """Пропускает только главного механика.

    Проверку роли даёт слой доступа (спека `access-and-subscription`): его `require_chief`
    кладётся в `app.state.require_chief`. Пока слой не подключён, доступа нет ни у кого —
    сводка стоимости не должна быть открытой. После слияния ветки доступа зависимость
    заменяется её `require_chief`.
    """
    guard = getattr(request.app.state, "require_chief", None)
    if guard is None:
        raise HTTPException(403, "Нужен код главного механика")
    guard(request)


@router.get("/summary", dependencies=[Depends(chief_only)])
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
