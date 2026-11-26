from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.config.limits import LimitsConfig


def _midnight(day: date, tz: ZoneInfo) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=tz)


def period_bounds(limits: LimitsConfig, now: datetime) -> tuple[datetime, datetime]:
    """Начало и конец периода лимита, в UTC: день — с 00:00, месяц — с 00:00 первого числа."""
    tz = ZoneInfo(limits.timezone)
    today = now.astimezone(tz).date()
    if limits.period == "day":
        start, end = today, today + timedelta(days=1)
    else:
        start = today.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
    return _midnight(start, tz).astimezone(UTC), _midnight(end, tz).astimezone(UTC)


def local_iso(moment: datetime, timezone: str) -> str:
    """Момент в часовом поясе лимита, ISO 8601 со смещением."""
    return moment.astimezone(ZoneInfo(timezone)).isoformat()
