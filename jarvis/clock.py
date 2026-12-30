"""Local dates for speech and recurring bells, instants for waits and appointments.

An ISO time without an offset follows the computer. An offset pins a moment, even
across a restart. Keep the two distinct on disk and convert for display at the
last moment. Local datetimes elsewhere in Jarvis are naive. fromtimestamp keeps
the fold bit, which plain subtraction and comparison of those datetimes ignore.
"""
from datetime import date, datetime, timedelta, timezone

SMALL_HOURS = 5  # the same night as the bedtime briefing


def now() -> datetime:
    return datetime.now()


def tomorrow(at: datetime) -> date:
    """Before bed, the coming morning can already be today's."""
    return at.date() + timedelta(days=at.hour >= SMALL_HOURS)


def named(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B}"


def fixed(at: datetime, wait: timedelta = timedelta()) -> datetime:
    """An ISO-serializable instant. Add waits in UTC, including time asleep."""
    return (at.astimezone(timezone.utc) + wait).astimezone()


def local(at: datetime) -> datetime:
    """An instant here, or a wall time here. If the clock skips it, use the first valid minute."""
    here = datetime.fromtimestamp(at.timestamp())
    if at.tzinfo or here == at:
        return here
    # A nonexistent local time round-trips to one side of the gap. Find its
    # end, also for half-hour changes. Don't move tomorrow's repeat with it.
    low, high = sorted((at.replace(fold=0).timestamp(), at.replace(fold=1).timestamp()))
    while high - low > 1:
        mid = (low + high) // 2
        if datetime.fromtimestamp(mid) < at:
            low = mid
        else:
            high = mid
    return datetime.fromtimestamp(high).replace(microsecond=0)


def read(iso: str) -> datetime:
    return local(datetime.fromisoformat(iso))


def elapsed(end: datetime, start: datetime) -> timedelta:
    """Real time, even if the two clocks show the same minute."""
    return end.astimezone(timezone.utc) - start.astimezone(timezone.utc)


def next_date(today: date, day: int, month: int | None) -> date | None:
    """The next time that date comes round, today included. Even 2096 to 2104."""
    for i in range(14 if month is None else 9):
        years, months = divmod(today.month - 1 + i, 12)
        try:
            d = date(today.year + years, months + 1, day) if month is None else date(today.year + i, month, day)
        except ValueError:
            continue
        if d >= today:
            return d
    return None


def event_times(event: dict, convert) -> dict:
    """Pin timed appointments for a cache or show them here. All-day entries are dates."""
    if event.get("all_day"):
        return event
    return {**event, **{k: convert(event[k]) for k in ("start", "end") if event.get(k)}}
