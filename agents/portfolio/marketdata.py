"""Prices as agent 4 reads them from `prices` (filled only by the one nightly price job, roadmap section 5).

Two things make the stored rows need care:
- **Splits.** Yahoo's closes are split-adjusted at the time they are fetched, and a stored row is never overwritten. So a row for a
  day before a split is in the old share basis if it was stored before the split, and in the new basis if it was fetched later
  (the 10-year history). A row stored on or before the split day (UTC date of `created_at` ≤ split day) is taken as the old basis.
  Everything here is turned into **today's basis** (the shares as they are now); `day_basis` turns a figure back into the
  shares of that day (for a buy price check or a dividend per share).
- **Dividends for SPY.** The adjusted close of rows stored on different nights has different bases, so the SPY shadow uses a
  total-return index built from the close and the dividend of each stored day (dividends reinvested on the ex-date) — the same
  thing the adjusted close means, without mixing bases.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from shared.sec.facts import SPLIT_FACTORS

SPY = "SPY"
GOLD = "GC=F"        # USD per troy ounce
USDTRY = "TRY=X"     # Yahoo USD/TRY (TL per USD); kept for days before TCMB_FROM
USDTRY_TCMB = "USDTRY.TCMB"  # TCMB forex selling rate, TL per USD
TCMB_FROM = "2026-09-01"     # owner decision: TCMB from this day; earlier days stay on Yahoo
OUNCE_GRAMS = 31.1035


@dataclass
class Row:
    day: str
    close: float | None
    dividend: float | None
    split_ratio: float | None
    created: str  # UTC date the row was stored
    event_class: str | None = None  # split / distribution / unverified, once the analysis has judged the event


def _is_split(r: Row) -> bool:
    """An event counts as a split for my shares when the SEC counts said so, or (not judged yet) when its ratio is a familiar
    split ratio. A spin-off adjustment such as 1.281 never multiplies a position (Yahoo audit F-04)."""
    if r.event_class == "split":
        return True
    return r.event_class in (None, "unverified") and any(abs(r.split_ratio / k - 1) < 1e-6 for k in SPLIT_FACTORS)


def rows(conn, symbol: str, upto: str | None = None) -> list[Row]:
    sql = "SELECT date, close, dividend, split_ratio, created_at, event_class FROM prices_effective WHERE symbol=?"
    args: list = [symbol]
    if upto:
        sql += " AND date <= ?"
        args.append(upto)
    return [Row(d, c, dv, s, (ca or "")[:10], ec) for d, c, dv, s, ca, ec in conn.execute(sql + " ORDER BY date", args)]


class Series:
    """One symbol's stored rows, in today's share basis (up to `upto`)."""

    def __init__(self, conn, symbol: str, upto: str | None = None):
        self.symbol = symbol
        self.raw = rows(conn, symbol, upto)
        self.splits = [(r.day, r.split_ratio) for r in self.raw if r.split_ratio and _is_split(r)]

    def _stored_factor(self, r: Row) -> float:
        """How many of today's shares one share of the row's own basis is (1 when the row is already in today's basis)."""
        f = 1.0
        for day, ratio in self.splits:
            if r.day < day and r.created <= day:
                f *= ratio
        return f

    def day_factor(self, day: str) -> float:
        """Today's shares per share held on `day` (the splits after that day)."""
        f = 1.0
        for d, ratio in self.splits:
            if d > day:
                f *= ratio
        return f

    def closes(self) -> list[tuple[str, float]]:
        return [(r.day, r.close / self._stored_factor(r)) for r in self.raw if r.close is not None]

    def dividends(self) -> list[tuple[str, float]]:
        """(ex-date, dividend per share in that day's shares)."""
        return [(r.day, r.dividend / self._stored_factor(r) * self.day_factor(r.day)) for r in self.raw if r.dividend]

    def close_on(self, day: str, max_gap_days: int | None = None) -> tuple[str, float] | None:
        """The latest close on or before `day`, in today's basis; with `max_gap_days`, None when it is older than that."""
        return _point_on(self.closes(), day, max_gap_days)

    def total_return(self) -> list[tuple[str, float]]:
        """A total-return index: dividends reinvested at the ex-date (a dividend on a day without a close waits for the next close)."""
        out, prev, pending, level = [], None, 0.0, None
        divs = dict(self.dividends())
        closes = self.closes()
        close_days = {d for d, _ in closes}
        events = sorted(set(close_days) | set(divs))
        cmap = dict(closes)
        for d in events:
            # dividend in today's basis on its ex-date (closes are in today's basis too)
            pending += divs.get(d, 0.0) / self.day_factor(d)
            if d not in cmap:
                continue
            c = cmap[d]
            level = c if prev is None else level * (c + pending) / prev
            pending = 0.0
            prev = c
            out.append((d, level))
        return out

    def weekly_closes(self) -> list[tuple[str, float]]:
        """The last close of each Monday–Friday week, keyed by that week's Friday."""
        weeks: dict[str, float] = {}
        for d, c in self.closes():
            day = date.fromisoformat(d)
            friday = day + timedelta(days=4 - day.weekday())  # a weekend day belongs to the Friday before
            weeks[friday.isoformat()] = c
        return sorted(weeks.items())


def _point_on(series: list[tuple[str, float]], day: str, max_gap_days: int | None) -> tuple[str, float] | None:
    """Find the most recent observation in a date-ordered series, respecting the freshness limit."""
    for d, v in reversed(series):
        if d <= day:
            if max_gap_days is not None and (date.fromisoformat(day) - date.fromisoformat(d)).days > max_gap_days:
                return None
            return d, v
    return None


def level_on(series: list[tuple[str, float]], day: str, max_gap_days: int | None = None) -> float | None:
    point = _point_on(series, day, max_gap_days)
    return point[1] if point else None


def usdtry_closes(conn, upto: str | None = None) -> list[tuple[str, float]]:
    """USD/TRY closes (TL per USD): Yahoo `TRY=X` before `TCMB_FROM`, TCMB `USDTRY.TCMB` from that day.
    After `TCMB_FROM` a missing day is not filled from Yahoo; the reader carries the previous TCMB rate."""
    yahoo = [(d, v) for d, v in Series(conn, USDTRY, upto).closes() if d < TCMB_FROM]
    tcmb = [(d, v) for d, v in Series(conn, USDTRY_TCMB, upto).closes() if d >= TCMB_FROM]
    return yahoo + tcmb


def usdtry_point(series: list[tuple[str, float]], day: str, max_gap_days: int | None = None) -> tuple[str, float] | None:
    """Rate on or before `day`. From `TCMB_FROM` only TCMB points count: a Yahoo rate from August is never carried forward."""
    if day >= TCMB_FROM:
        series = [(d, v) for d, v in series if d >= TCMB_FROM]
    return _point_on(series, day, max_gap_days)


def usdtry_on(conn, day: str) -> tuple[str, float] | None:
    return usdtry_point(usdtry_closes(conn, day), day)


def gold_gram_usd(conn, day: str) -> tuple[str, float] | None:
    got = Series(conn, GOLD, day).close_on(day)
    return (got[0], got[1] / OUNCE_GRAMS) if got else None
