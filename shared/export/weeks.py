"""ISO weeks by Turkey date (EXPORT_PLAN 1.4). A week is Monday 00:00 – Sunday 23:59:59 Turkey time."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from shared import clock

WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")


def iso_week(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def parse(week: str) -> tuple[int, int]:
    m = WEEK_RE.match(week)
    if not m:
        raise ValueError(f"not an ISO week: {week!r} (expected e.g. 2026-W49)")
    year, num = int(m.group(1)), int(m.group(2))
    date.fromisocalendar(year, num, 1)          # raises for a week the year does not have (e.g. 2027-W53)
    return year, num


def monday(week: str) -> date:
    year, num = parse(week)
    return date.fromisocalendar(year, num, 1)


def sunday(week: str) -> date:
    return monday(week) + timedelta(days=6)


def thursday(week: str) -> date:
    """The day that decides a week's month, quarter and ISO year (owner decision 2)."""
    return monday(week) + timedelta(days=3)


def bounds(week: str) -> tuple[str, str]:
    """(start, end) as UTC text: start is Monday 00:00 Turkey time, end the next Monday 00:00 (exclusive)."""
    start = datetime.combine(monday(week), time(), tzinfo=clock.LOCAL)
    end = start + timedelta(days=7)
    return clock.utc_iso(start), clock.utc_iso(end)


def of(dt: datetime) -> str:
    """The ISO week of a moment, by its Turkey date."""
    return iso_week(clock.local(dt).date())


def previous(now: datetime) -> str:
    """The ISO week before the one `now` falls in (Turkey date)."""
    return iso_week(clock.local(now).date() - timedelta(days=7))


def ended(week: str, now: datetime) -> bool:
    return clock.utc_iso(now) >= bounds(week)[1]


def following(week: str) -> str:
    return iso_week(monday(week) + timedelta(days=7))


def span(first: str, last: str) -> list[str]:
    """Every ISO week from `first` to `last`, both included, without gaps."""
    out, w = [], first
    while monday(w) <= monday(last):
        out.append(w)
        w = following(w)
    return out
