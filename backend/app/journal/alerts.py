from app.journal.recorder import Journal
from app.journal.records import KIND_ALERT, AlertType, alert_content

__all__ = ["AlertType", "alert_content", "record_alert"]


def record_alert(
    journal: Journal, alert_type: AlertType, text: str, step: int | None = None
) -> int:
    """Пишет тревогу в ленту; без `step` — к последнему записанному шагу агента."""
    return journal.record(
        KIND_ALERT, alert_content(alert_type, text, step if step is not None else journal.last_step)
    )
