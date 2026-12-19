"""How the system is judged (F1 + F2, roadmap 10.6): the monthly comparison block (first Sunday of each month) and the yearly
information block (the first Sunday of January). Both go into the Sunday summary; the weekly portfolio block keeps value and
weights only. Read only: nothing here writes.

    uv run python -m agents.portfolio.compare --day 2027-01-03          the blocks that Sunday's summary would carry, printed
    uv run python -m agents.portfolio.compare --day 2026-12-13 --force  both blocks, whatever the day

- **Dollar bucket** (the stocks): against SPY (does my picking work?) and US inflation (does it grow in real dollars?): the same
  money on the same days, as the SPY and gold shadows do. **TL bucket** (BES): its TL total from the first entry to the latest matching entry
  against TÜFE over the same months (the payments in between are inside the BES total).
- **Five years** from my first real buy: "month N of 60"; the rule written in advance: after 5 years behind SPY, new money goes to
  an index fund (the decision stays mine).
"""

from __future__ import annotations

import sys
from calendar import monthrange
from datetime import date

from agents.portfolio import value, watch
from agents.portfolio.block import pct, usd
from agents.portfolio.marketdata import GOLD, SPY, Series, level_on, usdtry_closes, usdtry_point
from shared.prices import inflation

BIST = "XU100.IS"
BTC = "BTC-USD"
YEARS = 5
CONTEXT = "In years when the S&P 500 rises more than 15%, a quality portfolio often lags."


def first_sunday(day: str) -> bool:
    d = date.fromisoformat(day)
    return d.weekday() == 6 and d.day <= 7


def months_since(first: str, day: str) -> int:
    """Month 1 starts on the first buy's day; month 2 a month later, and so on."""
    a, b = date.fromisoformat(first), date.fromisoformat(day)
    n = (b.year - a.year) * 12 + b.month - a.month
    return n + (1 if b.day >= a.day else 0)


def _month_ends(levels: list[tuple[str, float]]) -> list[tuple[str, float]]:
    ends: dict[str, float] = {}
    for d, v in levels:
        ends[d[:7]] = v
    return sorted(ends.items())


def spy_falls(conn, as_of: str, n: int = 12) -> list[str]:
    """The months among the last `n` complete ones when SPY (dividends in) ended lower than the month before."""
    ends = [(m, v) for m, v in _month_ends(Series(conn, SPY, as_of).total_return()) if m < as_of[:7]]
    out = []
    for (m0, v0), (m1, v1) in list(zip(ends, ends[1:]))[-n:]:
        if v1 < v0:
            out.append(f"{m1} {v1 / v0 - 1:+.1%}")
    return out


def bes_line(conn, as_of: str) -> str:
    rows = conn.execute("SELECT date, total_try FROM other_assets WHERE kind='bes' AND void=0 AND date <= ? AND total_try IS NOT NULL "
                        "ORDER BY date, id", (as_of,)).fetchall()
    if not rows:
        return "BES (TL) vs TÜFE: no BES entry yet."
    (d0, t0), (d1, t1) = rows[0], rows[-1]
    if d0 == d1:
        return f"BES (TL) vs TÜFE: one entry so far ({d0}, {t0:,.0f} TL); the comparison starts with the second."
    # Only compare actual BES observations. Never interpolate a missing balance.
    levels = {d[:7]: v for d, v in inflation.months(conn, inflation.TR_TUFE, as_of)}
    end = next(((d, v) for d, v in reversed(rows) if d[:7] in levels and d[:7] > d0[:7]), None)
    if d0[:7] not in levels or not end or not t0:
        latest = max(levels, default="none")
        return (f"BES (TL): {t1:,.0f} TL on {d1} · waiting for matching BES and TÜFE months "
                f"(start {d0[:7]}, latest TÜFE {latest})")
    d1, t1 = end
    change = levels[d1[:7]] / levels[d0[:7]] - 1
    return (f"BES (TL): {t0:,.0f} → {t1:,.0f} TL ({d0} → {d1}, {pct(t1 / t0 - 1)}, payments included) · "
            f"TÜFE over the same months {pct(change)}")


def _us_inflation_line(conn, as_of: str) -> str:
    """Replay holdings and cash flows at the CPI cutoff. Later trades must not enter either side."""
    cpi = inflation.months(conn, inflation.US_CPI, as_of)
    if not cpi:
        return "US inflation: waiting for CPI."
    last = date.fromisoformat(cpi[-1][0])
    cutoff = min(as_of, last.replace(day=monthrange(last.year, last.month)[1]).isoformat())
    p = value.compute(conn, cutoff)
    if not p.ledger or not p.first_buy or p.first_buy[:7] >= cutoff[:7]:
        return f"US inflation: waiting for a second month (latest CPI {cutoff[:7]})."
    if p.no_price:
        return f"US inflation: no recent close for {', '.join(p.no_price)} at {cutoff}."
    flows = [(d, a) for d, a, _, _ in p.ledger.flows]
    # _shadow uses the previous market close on holidays. CPI needs an exact month instead.
    months = {d[:7] for d, _ in cpi}
    missing = sorted({d[:7] for d, _ in flows} - months)
    if missing:
        return f"US inflation: missing CPI for {', '.join(missing)}."
    shadow = value._shadow("US inflation", cpi, flows, cutoff, p.put_in, p.got_back, False, max_gap_days=None)
    if shadow.value is None or p.stock_value is None:
        return f"US inflation: incomplete comparison at {cutoff}."
    gap = p.stock_value - shadow.value
    return (f"{p.first_buy} → {cutoff}: stocks {usd(p.stock_value)} ({pct(p.return_pct)}) · "
            f"US inflation {usd(shadow.value)} ({pct(shadow.return_pct)}) · "
            f"You vs US inflation: {'+' if gap >= 0 else '-'}{usd(abs(gap))}")


def monthly_block(conn, day: str) -> list[str]:
    as_of = watch.week_end_for(day)
    p = value.compute(conn, as_of)
    lines = [f"MONTHLY COMPARISON · {day[:7]} (closes of {as_of})"]
    if not p.first_buy or not p.ledger or not p.ledger.flows:
        lines.append("No buy yet: the comparison and the 5-year counter start with your first real buy.")
    else:
        shadows = [p.shadows.get("SPY"), p.shadows.get("Gold")]
        if p.no_price:  # a missing close is never $0 (live test 2026-12-13): no value, no return, no comparison this time
            lines.append(f"Dollar bucket (stocks): no recent close for {', '.join(p.no_price)} on {as_of} · put in "
                         f"{usd(p.put_in)} · got back {usd(p.got_back)} · the return and the comparison wait for the price "
                         "job (uv run python -m shared.prices)")
        else:
            lines.append(f"Dollar bucket (stocks): {usd(p.stock_value)} · put in {usd(p.put_in)} · got back "
                         f"{usd(p.got_back)} · return {pct(p.return_pct)}")
            lines.append("Same money, same days → " + " · ".join(
                f"{s.name} {usd(s.value)} ({pct(s.return_pct)})" if s is not None and s.value is not None else
                f"{s.name if s else 'SPY'} — (no figure)" for s in shadows))
            spy = shadows[0]
            if spy is not None and spy.value is not None:
                gap = p.stock_value - spy.value
                lines.append(f"You vs SPY: {'+' if gap >= 0 else '-'}{usd(abs(gap))}")
            lines.append(_us_inflation_line(conn, as_of))
        n = months_since(p.first_buy, as_of)
        lines.append(f"Month {n} of {YEARS * 12} since your first buy ({p.first_buy}). Written in advance: if after 5 years "
                     "you are behind SPY, new money goes to an index fund (your call).")
    falls = spy_falls(conn, as_of)
    lines.append("SPY fell in " + (f"{len(falls)} of the last 12 months: " + " · ".join(falls) if falls else
                                   "none of the last 12 months stored"))
    lines.append(bes_line(conn, as_of))
    lines += [inflation.text(conn, inflation.US_CPI, as_of), inflation.text(conn, inflation.TR_TUFE, as_of)]
    lines.append(CONTEXT)
    return lines


def _year_change(levels: list[tuple[str, float]], year: int) -> float | None:
    a = level_on(levels, f"{year - 1}-12-31", value.PRICE_GAP_DAYS)
    b = level_on(levels, f"{year}-12-31", value.PRICE_GAP_DAYS)
    if not a or b is None:
        return None
    return b / a - 1


def _usdtry_year_change(conn, upto: str, year: int) -> float | None:
    levels = usdtry_closes(conn, upto)
    a = usdtry_point(levels, f"{year - 1}-12-31", value.PRICE_GAP_DAYS)
    b = usdtry_point(levels, f"{year}-12-31", value.PRICE_GAP_DAYS)
    if not a or not b:
        return None
    return b[1] / a[1] - 1


def _in_usd(conn, symbol: str, upto: str) -> list[tuple[str, float]]:
    rate = usdtry_closes(conn, upto)
    out = []
    for d, c in Series(conn, symbol, upto).closes():
        got = usdtry_point(rate, d, value.PRICE_GAP_DAYS)
        r = got[1] if got else None
        if r:
            out.append((d, c / r))
    return out


def _cpi_year(conn, symbol: str, year: int) -> str:
    c = inflation.change(conn, symbol, f"{year}-12-31")
    if c is None or c["yearly"] is None or not c["month"].startswith(f"{year}-"):
        return "—"
    return f"{pct(c['yearly'])} ({year - 1}-{c['month'][5:]} → {c['month']})"


def yearly_block(conn, day: str) -> list[str]:
    year = date.fromisoformat(day).year - 1
    upto = f"{year + 1}-01-15"
    rows = [("SPY (dividends in)", _year_change(Series(conn, SPY, upto).total_return(), year)),
            ("Gold", _year_change(Series(conn, GOLD, upto).closes(), year)),
            ("BIST 100 in $", _year_change(_in_usd(conn, BIST, upto), year)),
            ("USD/TRY", _usdtry_year_change(conn, upto, year)),
            ("Bitcoin", _year_change(Series(conn, BTC, upto).closes(), year))]
    lines = [f"THE YEAR {year} (information only)"]
    lines.append(" · ".join(f"{name} {pct(v)}" for name, v in rows))
    lines.append(f"TÜFE {_cpi_year(conn, inflation.TR_TUFE, year)} · US inflation {_cpi_year(conn, inflation.US_CPI, year)}")
    missing = [n for n, v in rows if v is None]
    if missing:
        lines.append(f"(No figure for {', '.join(missing)}: two year-end closes are needed.)")
    return lines


def blocks(conn, day: str, force: bool = False) -> list[str]:
    """The Sunday summary's extra lines for `day`: the monthly block on the first Sunday, the yearly block in January too."""
    out: list[str] = []
    if force or first_sunday(day):
        out += [""] + monthly_block(conn, day)
        if force or date.fromisoformat(day).month == 1:
            out += [""] + yearly_block(conn, day)
    return out


def main(argv: list[str] | None = None) -> int:
    from shared import clock
    from shared import db as dbmod
    argv = sys.argv[1:] if argv is None else argv
    force = "--force" in argv
    args = [a for a in argv if a != "--force"]
    if args and (args[0] != "--day" or len(args) != 2):
        print("usage: python -m agents.portfolio.compare [--day YYYY-MM-DD] [--force]")
        return 2
    day = args[1] if args else clock.today_local()
    conn = dbmod.connect_readonly()
    try:
        lines = blocks(conn, day, force)
    finally:
        conn.close()
    print("\n".join(lines[1:]) if lines else f"{day} is not the first Sunday of a month: no comparison block (use --force).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
