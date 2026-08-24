from datetime import datetime, date, time, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

def parse_iso_datetime(dt_str: str) -> datetime:
    """
    Parses an ISO format string (e.g. 2026-10-25T09:00:00, 2026-10-25T09:00:00Z, 2026-10-25T09:00:00+02:00).
    Converts to naive datetime so psycopg2 doesn't shift timezone to local OS time when persisting to PostgreSQL.
    """
    if dt_str.endswith("Z"):
        dt_str = dt_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(dt_str)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt

def format_iso_datetime(dt: datetime | Any) -> str:
    """
    Formats a datetime to ISO 8601 string preserving string compatibility.
    """
    return dt.isoformat()

def get_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except Exception:
        # Default fallback if timezone unknown
        return ZoneInfo("UTC")

def validate_timezone(tz_name: str) -> bool:
    """
    Returns True if tz_name is a valid IANA timezone string, False otherwise.
    """
    try:
        ZoneInfo(tz_name)
        return True
    except Exception:
        return False

def generate_wall_clock_occurrences(
    start_dt: datetime,
    end_dt: datetime,
    repeat_until: date,
    tz_name: str
) -> list[tuple[datetime, datetime]]:
    """
    Generates weekly occurrences that maintain the exact same wall-clock time
    in the specified timezone (e.g. America/Denver or Europe/Berlin), even across DST transitions.
    Returns a list of (start_datetime, end_datetime) tuples with naive wall-clock datetimes.
    """
    tz = get_zoneinfo(tz_name)
    
    if start_dt.tzinfo is None:
        local_start = start_dt.replace(tzinfo=tz)
    else:
        local_start = start_dt.astimezone(tz)
        
    if end_dt.tzinfo is None:
        local_end = end_dt.replace(tzinfo=tz)
    else:
        local_end = end_dt.astimezone(tz)

    duration = local_end - local_start
    wall_time_start = local_start.time()

    occurrences = []
    current_date = local_start.date()
    
    while current_date <= repeat_until:
        # Construct the naive datetime on current_date at exact wall-clock time
        curr_local_start = datetime.combine(current_date, wall_time_start)
        curr_local_end = curr_local_start + duration
        
        occurrences.append((curr_local_start, curr_local_end))
        
        # Advance by 7 days in wall-clock date space
        current_date = date.fromordinal(current_date.toordinal() + 7)
        
    return occurrences
