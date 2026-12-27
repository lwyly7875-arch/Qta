from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

RIYADH = ZoneInfo("Asia/Riyadh")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def to_riyadh(value: datetime) -> datetime:
    return ensure_utc(value).astimezone(RIYADH)


def riyadh_local_string(value: datetime) -> str:
    return to_riyadh(value).strftime("%Y-%m-%dT%H:%M")


def parse_riyadh_local(value: str) -> datetime:
    """Parse 'YYYY-MM-DDTHH:MM' as Asia/Riyadh time and return UTC."""
    parsed = datetime.strptime(value[:16], "%Y-%m-%dT%H:%M")
    return parsed.replace(tzinfo=RIYADH).astimezone(timezone.utc)


def parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")[:2]
    h, m = int(hour), int(minute)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("invalid time")
    return time(h, m)


def publish_slot_utc(day: date, publish_time: str, tz_name: str = "Asia/Riyadh") -> datetime:
    tz = ZoneInfo(tz_name)
    t = parse_hhmm(publish_time)
    return datetime.combine(day, t, tzinfo=tz).astimezone(timezone.utc)


def next_available_slot(
    now: datetime,
    publish_time: str,
    daily_count: int,
    existing_counts: dict[date, int],
    tz_name: str = "Asia/Riyadh",
    min_lead_minutes: int = 5,
) -> datetime:
    """Return the next publish slot with free capacity.

    existing_counts maps Riyadh calendar dates to active scheduled posts.
    """
    tz = ZoneInfo(tz_name)
    local_now = ensure_utc(now).astimezone(tz)
    today_local = local_now.date()
    earliest = ensure_utc(now) + timedelta(minutes=min_lead_minutes)
    daily_count = max(1, int(daily_count))
    for offset in range(0, 370):
        day = today_local + timedelta(days=offset)
        if existing_counts.get(day, 0) >= daily_count:
            continue
        slot = publish_slot_utc(day, publish_time, tz_name)
        if slot >= earliest:
            return slot
    raise RuntimeError("No free publish slot found in the next year")


def today_bounds_utc(now: datetime | None = None, tz_name: str = "Asia/Riyadh") -> tuple[datetime, datetime]:
    tz = ZoneInfo(tz_name)
    local_now = ensure_utc(now or utcnow()).astimezone(tz)
    start = datetime.combine(local_now.date(), time.min, tzinfo=tz).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    return start, end
