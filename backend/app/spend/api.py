from fastapi import APIRouter, Depends, Request

from app.access.guard import require_chief
from app.spend.ledger import SpendReport
from app.spend.period import local_iso

router = APIRouter(prefix="/subscription", tags=["subscription"])


def usage_body(report: SpendReport, warning_share, timezone: str) -> dict:
    return {
        "spent_usd": float(report.spent_usd),
        "limit_usd": float(report.limit_usd),
        "share": float(report.share),
        "warning": report.share >= warning_share,
        "cycles": report.cycles,
        "period_start": local_iso(report.period_start, timezone),
        "period_end": local_iso(report.period_end, timezone),
    }


@router.get("/usage", dependencies=[Depends(require_chief)])
def usage(request: Request) -> dict:
    """Расход за период для плашки главного механика."""
    ledger = request.app.state.ledger
    limits = ledger.limits
    return usage_body(ledger.report(), limits.warning_share, limits.timezone)
