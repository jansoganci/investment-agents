"""Monthly inflation indexes for F1 + F2 (roadmap 10.6): US CPI from FRED and TÜFE from TCMB EVDS 3, stored in `prices` as one
row a month (date = the month's first day, close = the index; a day already stored is never overwritten).

    inflation.update(conn)                     the nightly price job calls it (cheap: one small file + one small JSON)
    inflation.change(conn, US_CPI, "2026-12-13")  the last month with a value, its monthly and yearly change

- **US CPI:** FRED series `CPIAUCNS` (all items, not seasonally adjusted, 1982-84 = 100), its public CSV; no key. FRED gets a
  second try with a longer wait; if it still fails, the same index comes from BLS, its official source (series `CUUR0000SA0`,
  public API version 1, the last three years, no key). The live test of 2026-12-13 timed out on FRED twice.
- **TÜFE:** EVDS series `TP.TUKFIY2025.GENEL` (general CPI, 2025 = 100). The key is `EVDS_API_KEY` from `.env` and goes in the
  request's `key` header, never in the address (my decision, 2026-12-11).
- **Changes:** monthly = this month ÷ last month − 1; yearly = this month ÷ the same month a year earlier − 1 (not a 12-month
  average). Always the last month that has a value: a month not out yet is never shown as new.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date

from shared import clock

US_CPI = "US_CPI"
TR_TUFE = "TR_TUFE"
FRED_SERIES = "CPIAUCNS"
FRED_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={FRED_SERIES}"
FRED_RETRY_TIMEOUT = 90         # seconds for FRED's second try (the first uses `_get`'s 30)
BLS_SERIES = "CUUR0000SA0"      # the same index as CPIAUCNS: CPI-U, US city average, all items, not seasonally adjusted
BLS_URL = f"https://api.bls.gov/publicAPI/v1/timeseries/data/{BLS_SERIES}"
EVDS_SERIES = "TP.TUKFIY2025.GENEL"
EVDS_BASE = "https://evds3.tcmb.gov.tr/igmevdsms-dis/"
EVDS_FROM = "01-01-2024"        # the 2025 = 100 series starts in 2025; a year before is asked to be safe
FRED_FROM = "2015-01-01"        # kept: ten years is enough for every comparison
PLAUSIBLE = (1.0, 100000.0)
USER_AGENT = "investment-agents/1.0 (personal research)"
NAMES = {US_CPI: "US inflation (FRED CPIAUCNS)", TR_TUFE: "TÜFE (TCMB EVDS TP.TUKFIY2025.GENEL)"}


class InflationError(RuntimeError):
    pass


def _get(url: str, headers: dict | None = None, timeout: float = 30) -> str:
    """The answer's text. Replaced in tests. The EVDS key travels in `headers` only."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.read().decode("utf-8-sig", errors="replace")
    except urllib.error.HTTPError as error:
        raise InflationError(f"{url.split('/')[2]} answered HTTP {error.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise InflationError(f"{url.split('/')[2]} could not be reached ({type(error).__name__})") from None


def parse_fred(text: str) -> list[tuple[str, float]]:
    """FRED's CSV (`observation_date,CPIAUCNS` or the older `DATE,CPIAUCNS`) → [(YYYY-MM-01, index)]; '.' = no figure."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or len(rows[0]) < 2 or "date" not in rows[0][0].lower() or rows[0][1].strip() != FRED_SERIES:
        raise InflationError(f"FRED's file is not the known layout (header: {', '.join(rows[0][:3]) if rows else 'empty'})")
    out = []
    for r in rows[1:]:
        if len(r) < 2 or not re.match(r"^\d{4}-\d{2}-\d{2}$", r[0].strip()):
            continue
        try:
            out.append((r[0].strip()[:8] + "01", float(r[1])))
        except ValueError:
            continue
    return out


def parse_bls(text: str) -> list[tuple[str, float]]:
    """BLS' JSON (`Results.series[0].data`: [{"year": "2026", "period": "M10", "value": "324.1"}, …]) → [(YYYY-MM-01, index)].
    M13 (the year's average) and a value that is not a number ('-', a month not published) are skipped."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise InflationError("BLS did not answer with JSON") from None
    if not isinstance(data, dict) or data.get("status") != "REQUEST_SUCCEEDED":
        msg = data.get("message") if isinstance(data, dict) else None
        raise InflationError(f"BLS did not succeed ({'; '.join(map(str, msg)) if msg else 'no status'})")
    try:
        rows = data["Results"]["series"][0]["data"]
    except (KeyError, IndexError, TypeError):
        raise InflationError("BLS' answer has no series data") from None
    out = []
    for r in rows:
        period, year = str(r.get("period", "")), str(r.get("year", ""))
        if not re.match(r"^M(0[1-9]|1[0-2])$", period) or not re.match(r"^\d{4}$", year):
            continue
        try:
            out.append((f"{year}-{period[1:]}-01", float(r.get("value"))))
        except (TypeError, ValueError):
            continue
    return sorted(out)


def _us_cpi(get) -> tuple[list[tuple[str, float]], str]:
    """(rows, source): FRED, FRED once more with a longer wait when it could not be reached, then BLS."""
    errors = []
    for timeout in (None, FRED_RETRY_TIMEOUT):
        try:
            text = get(FRED_URL) if timeout is None else get(FRED_URL, None, timeout)
            return [r for r in parse_fred(text) if r[0] >= FRED_FROM], "fred"
        except InflationError as exc:
            errors.append(f"FRED: {exc}")
            if "could not be reached" not in str(exc):
                break  # an answer in an unknown layout does not get better on a second try
    try:
        return parse_bls(get(BLS_URL)), "bls"
    except InflationError as exc:
        raise InflationError("; ".join(errors + [f"BLS: {exc}"])) from None


def _month(tarih: str) -> str | None:
    """EVDS dates for a monthly series: '2025-1' (usual), '01-2025' or '01-01-2025' → '2025-01-01'."""
    t = tarih.strip()
    for pat, y, m in ((r"^(\d{4})-(\d{1,2})$", 1, 2), (r"^(\d{1,2})-(\d{4})$", 2, 1), (r"^\d{1,2}-(\d{1,2})-(\d{4})$", 2, 1)):
        hit = re.match(pat, t)
        if hit:
            return date(int(hit[y]), int(hit[m]), 1).isoformat()
    return None


def parse_evds(text: str) -> list[tuple[str, float]]:
    """EVDS' JSON (`items`: [{"Tarih": "2025-1", "TP_TUKFIY2025_GENEL": "100.95", …}]) → [(YYYY-MM-01, index)]."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise InflationError("EVDS did not answer with JSON (is EVDS_API_KEY right?)") from None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise InflationError("EVDS' answer has no `items` list")
    field = EVDS_SERIES.replace(".", "_")
    out = []
    for it in items:
        month = _month(str(it.get("Tarih") or ""))
        raw = it.get(field)
        if month is None or raw in (None, "", "null"):
            continue
        try:
            out.append((month, float(raw)))
        except (TypeError, ValueError):
            continue
    return out


def evds_url(today: str) -> str:
    d = date.fromisoformat(today)
    return (f"{EVDS_BASE}series={EVDS_SERIES}&startDate={EVDS_FROM}&endDate={d.day:02d}-{d.month:02d}-{d.year}"
            "&type=json&frequency=5")  # 5 = monthly


def _store(conn, symbol: str, rows: list[tuple[str, float]], source: str, today: str, created: str) -> int:
    new = 0
    for month, value in rows:
        if month > today:
            continue
        if not PLAUSIBLE[0] < value < PLAUSIBLE[1]:
            raise InflationError(f"{symbol} {value} for {month[:7]} is not a plausible index")
        cur = conn.execute("INSERT OR IGNORE INTO prices (symbol, date, close, adj_close, currency, source, created_at) "
                           "VALUES (?, ?, ?, ?, 'index', ?, ?)", (symbol, month, value, value, source, created))
        new += cur.rowcount
    return new


def update(conn, get=None, now=None, key: str | None = None) -> tuple[dict[str, int], list[str]]:
    """Fetch both indexes; ({symbol: new months}, [problems]). One failing source does not stop the other."""
    get = get or _get
    today = clock.today_local(now)
    created = clock.utc_iso(now)
    new: dict[str, int] = {}
    problems: list[str] = []
    try:
        rows, source = _us_cpi(get)
        new[US_CPI] = _store(conn, US_CPI, rows, source, today, created)
    except InflationError as exc:
        problems.append(f"{US_CPI}: {exc}")
    key = key if key is not None else os.environ.get("EVDS_API_KEY", "")
    if not key:
        problems.append(f"{TR_TUFE}: no EVDS_API_KEY in .env (TÜFE is not fetched)")
    else:
        try:
            new[TR_TUFE] = _store(conn, TR_TUFE, parse_evds(get(evds_url(today), {"key": key})), "evds", today, created)
        except InflationError as exc:
            problems.append(f"{TR_TUFE}: {exc}")
    conn.commit()
    return new, problems


def last_source(conn, symbol: str) -> str | None:
    row = conn.execute("SELECT source FROM prices WHERE symbol=? ORDER BY date DESC LIMIT 1", (symbol,)).fetchone()
    return row[0] if row else None


def months(conn, symbol: str, upto: str | None = None) -> list[tuple[str, float]]:
    sql = "SELECT date, close FROM prices WHERE symbol=? AND close IS NOT NULL"
    args: list = [symbol]
    if upto:
        sql += " AND date <= ?"
        args.append(upto)
    return [(d, c) for d, c in conn.execute(sql + " ORDER BY date", args)]


def _shift(month: str, n: int) -> str:
    d = date.fromisoformat(month)
    k = d.year * 12 + d.month - 1 + n
    return date(k // 12, k % 12 + 1, 1).isoformat()


def change(conn, symbol: str, upto: str | None = None) -> dict | None:
    """The last month with a value on or before `upto`: {month, index, monthly, yearly}; a change is None when its other
    month is missing."""
    rows = dict(months(conn, symbol, upto))
    if not rows:
        return None
    last = max(rows)
    prev, year_ago = rows.get(_shift(last, -1)), rows.get(_shift(last, -12))
    return {"month": last[:7], "index": rows[last], "monthly": rows[last] / prev - 1 if prev else None,
            "yearly": rows[last] / year_ago - 1 if year_ago else None}


def text(conn, symbol: str, upto: str | None = None) -> str:
    c = change(conn, symbol, upto)
    if c is None:
        return f"{NAMES[symbol]}: no figure stored yet"
    m = f"{c['monthly']:+.2%}" if c["monthly"] is not None else "—"
    y = f"{c['yearly']:+.2%}" if c["yearly"] is not None else "—"
    return f"{NAMES[symbol]} {c['month']}: index {c['index']:.2f} · month {m} · year {y}"
