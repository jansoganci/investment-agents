"""Checks on a Yahoo answer before any row is stored (Yahoo audit, F-02 / F-03 / F-07).

A row that fails is not stored and is reported with a short reason; the rest of the answer is kept.
Validation rules depend on the kind of symbol (stock / fund / index, currency pair, future, crypto, rate).
"""
from __future__ import annotations

from datetime import date
from math import isfinite

MAX_SPLIT = 200.0          # a split ratio outside 1/200 … 200 is not a real split
FX_DAILY_MOVE = 0.25       # a currency pair that moves more than 25 % in one day is a bad row
PRICE_JUMP = 10.0          # a stock / index / future close 10x above or below the last stored close (no split nearby) is a bad row
FX_RANGE = (1e-5, 1e5)
# Yahoo uses a caret for both index levels and Treasury yields. Only known yield symbols get the rate checks.
RATE_SYMBOLS = frozenset({"^IRX", "^FVX", "^TNX", "^TYX"})


def kind(symbol: str) -> str:
    s = symbol.upper()
    if s.endswith("=X"):
        return "fx"
    if s.endswith("=F"):
        return "future"
    if s in RATE_SYMBOLS:
        return "rate"
    if s.endswith("-USD") or s.endswith("-EUR"):
        return "crypto"
    return "equity"  # stocks, funds and index levels (e.g. ^GSPC, ^IXIC, XU100.IS)


def round_the_clock(symbol: str) -> bool:
    """Instruments whose daily bar is still moving until the next calendar day (no closing bell)."""
    return kind(symbol) in ("fx", "future", "crypto")


def _near(day: str, events: dict, span: int = 3) -> bool:
    d = date.fromisoformat(day).toordinal()
    return any(abs(date.fromisoformat(e).toordinal() - d) <= span for e in events)


def clean(symbol: str, parsed: dict, last_stored: float | None = None, known_currency: str | None = None):
    """Returns (rows, dividends, splits, rejects) from `yahoo.parse_chart` output.

    `rows`: {day: (close, adj)} · `dividends`, `splits`: {day: value} · `rejects`: ["2026-12-01 close: not a number", …].
    """
    k = kind(symbol)
    rejects: list[str] = []
    splits: dict[str, float] = {}
    for day, ratio in parsed["splits"]:
        if ratio is None or not isfinite(ratio) or ratio <= 0 or ratio > MAX_SPLIT or ratio < 1 / MAX_SPLIT:
            rejects.append(f"{day} split {ratio!r}: not a usable ratio")
        else:
            splits[day] = ratio
    divs: dict[str, float] = {}
    for day, amount in parsed["dividends"]:
        if amount is None or not isfinite(amount) or amount <= 0:
            rejects.append(f"{day} dividend {amount!r}: not a usable amount")
        else:
            divs[day] = amount
    cur = parsed.get("currency")
    if known_currency and cur and cur != known_currency:
        return {}, {}, {}, [f"currency changed {known_currency} → {cur}: answer refused"]
    rows: dict[str, tuple] = {}
    prev = last_stored
    seen: dict[str, float] = {}
    conflicts: set[str] = set()
    for day, close, _adj in parsed["rows"]:  # two bars for one date that disagree: neither is trusted
        if close is not None and isfinite(close):
            if day in seen and abs(seen[day] - close) > max(1e-9, 5e-4 * abs(close)):
                conflicts.add(day)
            seen.setdefault(day, close)
    for day in sorted(conflicts):
        rejects.append(f"{day} close: two bars for the same date disagree")
    for day, close, adj in sorted(parsed["rows"]):
        if day in conflicts:
            continue
        if date.fromisoformat(day).weekday() >= 5 and k != "crypto":
            rejects.append(f"{day} close: weekend bar")
            continue
        if close is None or not isfinite(close) or close <= 0:
            if close is not None:
                rejects.append(f"{day} close {close!r}: not a positive number")
            continue
        if k == "fx" and not FX_RANGE[0] <= close <= FX_RANGE[1]:
            rejects.append(f"{day} close {close}: outside the range of a currency pair")
            continue
        if k == "rate" and abs(close) > 1000:
            rejects.append(f"{day} close {close}: not a plausible level")
            continue
        if adj is not None and (not isfinite(adj) or adj <= 0):
            adj = None
        if prev and k in ("equity", "future") and not _near(day, splits):
            if close > prev * PRICE_JUMP or close < prev / PRICE_JUMP:
                rejects.append(f"{day} close {close}: more than {PRICE_JUMP:.0f}x the previous close, no split")
                continue
        if prev and k == "fx" and abs(close / prev - 1) > FX_DAILY_MOVE:
            rejects.append(f"{day} close {close}: moved more than {FX_DAILY_MOVE:.0%} in a day")
            continue
        rows[day] = (close, adj)
        prev = close
    return rows, divs, splits, rejects
