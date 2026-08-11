"""Utilitaires temps: tout est stocke en UTC."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def to_local(value: datetime, tz_name: str) -> datetime:
    return ensure_utc(value).astimezone(ZoneInfo(tz_name))


def local_day_bounds(day: datetime, tz_name: str) -> tuple[datetime, datetime]:
    """Retourne le debut et la fin du jour local, exprimes en UTC."""
    tz = ZoneInfo(tz_name)
    local = ensure_utc(day).astimezone(tz)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return ensure_utc(start), ensure_utc(start + timedelta(days=1))
