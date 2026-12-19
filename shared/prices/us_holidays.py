"""US market holidays by rule (no list to maintain, no library): the days on which COMEX gold has no daily close of its own.

COMEX (checked 2026-12-19): on these days CME Globex either stays closed (Good Friday, Christmas, New Year) or trades only until an
early halt with no settlement, and those trades belong to the next trade date (e.g. Thanksgiving 2026-11-26 → Friday 2026-11-27).
A shortened session that does settle (the day after Thanksgiving, 24 and 31 December, 3 July when the 4th is a weekday) is a
trading day and is NOT in this set: Yahoo has a GC=F bar on all 25 such weekdays 2017–2025.

New Year's Day (a Saturday is not moved back), Martin Luther King Jr. Day, Presidents' Day, Good Friday, Memorial Day, Juneteenth
(from 2022), Independence Day, Labor Day, Thanksgiving and Christmas; a Saturday holiday is kept on the Friday before, a Sunday
holiday on the Monday after. Checked 2026-12-19 against Yahoo's ten-year GC=F history: 92 of 94 rule days have no Yahoo bar; the
other two (2023-11-23, 2025-07-04) are stray holiday bars. One-off closures (a national day of mourning) are not predicted.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache


def _easter(y: int) -> date:
    """Gregorian Easter Sunday (anonymous algorithm)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month = (h + m - 7 * n + 114) // 31
    return date(y, month, (h + m - 7 * n + 114) % 31 + 1)


def _nth(y: int, month: int, weekday: int, n: int) -> date:
    """The n-th `weekday` (Monday = 0) of the month; n = -1 is the last one."""
    if n > 0:
        first = date(y, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = (date(y + 1, 1, 1) if month == 12 else date(y, month + 1, 1)) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(d: date, saturday_to_friday: bool = True) -> date | None:
    if d.weekday() == 5:
        return d - timedelta(days=1) if saturday_to_friday else None
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


@lru_cache(maxsize=None)
def us_market_holidays(year: int) -> frozenset[date]:
    days = {_observed(date(year, 1, 1), saturday_to_friday=False), _nth(year, 1, 0, 3), _nth(year, 2, 0, 3),
            _easter(year) - timedelta(days=2), _nth(year, 5, 0, -1), _observed(date(year, 7, 4)), _nth(year, 9, 0, 1),
            _nth(year, 11, 3, 4), _observed(date(year, 12, 25))}
    if year >= 2022:
        days.add(_observed(date(year, 6, 19)))
    return frozenset(d for d in days if d is not None)


def is_us_market_holiday(day: str) -> bool:
    d = date.fromisoformat(day)
    return d in us_market_holidays(d.year)
