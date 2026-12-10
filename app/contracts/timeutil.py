from datetime import date, datetime, timedelta, timezone
import re

DHAKA = timezone(timedelta(hours=6))
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_ts(value: object) -> datetime | None:
    """Parse an ISO-8601 Bangladesh timestamp string (YYYY-MM-DDTHH:MM:SS+06:00)."""
    if not isinstance(value, str) or not TS_RE.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def parse_date(value: object) -> date | None:
    """Parse a calendar date string (YYYY-MM-DD)."""
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def dhaka_hour(ts: datetime) -> int:
    """Return the 0-23 hour in Bangladesh Standard Time."""
    return ts.astimezone(DHAKA).hour


def dhaka_date(ts: datetime) -> date:
    """Return the calendar date in Bangladesh Standard Time."""
    return ts.astimezone(DHAKA).date()


def hour_key(ts: datetime) -> str:
    """Return the Dhaka hour bucket key formatted as YYYY-MM-DDTHH."""
    return ts.astimezone(DHAKA).strftime("%Y-%m-%dT%H")


def floor_minutes(earlier: datetime, later: datetime) -> int:
    """Return whole minutes elapsed from earlier to later, rounded down."""
    return int((later - earlier).total_seconds() // 60)
