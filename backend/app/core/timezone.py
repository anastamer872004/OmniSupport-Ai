"""Cross-platform timezone resolver supporting IANA names without OS tzdata crashes."""

from datetime import UTC, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FALLBACK_OFFSETS_HOURS: dict[str, int] = {
    "Africa/Cairo": 2,
    "Asia/Riyadh": 3,
    "Asia/Dubai": 4,
    "Europe/London": 0,
    "UTC": 0,
}


class TimezoneResolver:
    """Resolves IANA timezone names safely across Linux containers and Windows hosts."""

    @staticmethod
    def resolve(tz_name: str) -> tzinfo:
        """Return ZoneInfo when OS tzdata is available, else a deterministic fixed offset."""
        cleaned = tz_name.strip() or "Africa/Cairo"
        try:
            return ZoneInfo(cleaned)
        except ZoneInfoNotFoundError:
            offset_hours = FALLBACK_OFFSETS_HOURS.get(cleaned, 0)
            if offset_hours == 0 and cleaned.upper() == "UTC":
                return UTC
            return timezone(timedelta(hours=offset_hours), name=cleaned)
