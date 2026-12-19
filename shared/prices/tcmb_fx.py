"""USD/TRY from TCMB: EVDS series `TP.DK.USD.S` (indicative forex selling rate) into `prices` as symbol `USDTRY.TCMB`.
Yahoo's `TRY=X` rows are never touched.

    uv run python -m shared.prices.tcmb_fx                      the daily job (08:00 Turkey time): up to today
    uv run python -m shared.prices.tcmb_fx --backfill            once: 2026-09-01 … 2026-12-18 in one EVDS query

- **Date = the day the rate is valid (EVDS' own dating, owner decision 2026-12-19).** EVDS dates a rate by the day it applies: the
  value on day D is the `ForexSelling` of TCMB's daily table published on the previous bulletin day (checked 77/77, no difference,
  1 September – 18 December 2026). So the 08:00 run stores today's row, which is yesterday's published rate. EVDS also shows a
  rate under a later day as soon as it is published (Friday's table appears under Monday); a day after today is never asked for.
- One EVDS request per run, a date range in one query; the key travels in the `key` header only (as for TÜFE).
- A day with no value (weekend, holiday) gets no row; EVDS' own value for a working half day (e.g. an eve) is stored as given.
  A weekend day WITH a value is refused.
- A gap after the last stored day is filled whole in the same query, however long.
- A stored day is never overwritten; a different value from EVDS later is reported, not written.
- A move of more than 5% from the previous stored day, or an implausible rate, is refused and reported, and later days wait: the
  refused day is asked again on the next run instead of being left behind (it stays a problem until EVDS' value passes).
- Source archive (schema 19): each EVDS answer is kept as received (`source_records`, source `tcmb_evds`, kind `fx_series`,
  ticker `USDTRY.TCMB`; the key is never in it); a run that stores rows from it links it in `source_uses` (role `price_rows`).
  A failed request leaves an error event. Recording is active only inside a logged job (`main`), as for SEC and Yahoo.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta

from shared import clock, source_archive
from shared.prices import inflation

SYMBOL = "USDTRY.TCMB"
SERIES = "TP.DK.USD.S"
SOURCE = "tcmb_evds"
JOB = "tcmb_fx"
ARCHIVE_SOURCE, ARCHIVE_KIND, ARCHIVE_ROLE = "tcmb_evds", "fx_series", "price_rows"
BACKFILL = ("2026-09-01", "2026-12-18")
LOOKBACK_DAYS = 10          # only when nothing is stored yet; a gap after a stored day is always filled whole
MAX_DAY_MOVE = 0.05
PLAUSIBLE = (1.0, 1000.0)


class FxError(RuntimeError):
    pass


def _evds_day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day:02d}-{d.month:02d}-{d.year}"


def evds_url(start: str, end: str) -> str:
    return (f"{inflation.EVDS_BASE}series={SERIES}&startDate={_evds_day(start)}&endDate={_evds_day(end)}"
            "&type=json&frequency=1")  # 1 = daily, no aggregation


def parse(text: str) -> list[tuple[str, float | None]]:
    """EVDS JSON → [(YYYY-MM-DD, rate or None)]. Accepts '18-12-2026' (daily) dates only."""
    try:
        data = json.loads(text)
    except ValueError:
        raise FxError("EVDS did not answer with JSON (is EVDS_API_KEY right?)") from None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise FxError("EVDS' answer has no `items` list")
    field = SERIES.replace(".", "_")
    out = []
    for item in items:
        raw_day = str(item.get("Tarih", ""))
        try:
            dd, mm, yyyy = raw_day.split("-")
            day = date(int(yyyy), int(mm), int(dd)).isoformat()
        except ValueError:
            raise FxError(f"EVDS date {raw_day!r} is not a daily date") from None
        value = item.get(field)
        out.append((day, None if value in (None, "", "null") else float(value)))
    return out


def window(conn, today: str) -> tuple[str, str] | None:
    """The days the daily job asks for: every day after the last stored day up to today (today's rate was published yesterday),
    however long the gap (one query); with nothing stored yet, the last LOOKBACK_DAYS (the history comes from --backfill)."""
    end = today
    last = conn.execute("SELECT MAX(date) FROM prices WHERE symbol=?", (SYMBOL,)).fetchone()[0]
    if last:
        start = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
    else:
        start = (date.fromisoformat(end) - timedelta(days=LOOKBACK_DAYS)).isoformat()
    return (start, end) if start <= end else None


def store(conn, rows, start: str, end: str, created: str) -> tuple[int, list[str]]:
    """Store in date order. A working day whose rate fails a check (implausible, too large a move) STOPS the run there: no later
    day is stored, so the next run asks again from that day and it can never fall behind the last stored day and be skipped.
    A weekend value, a day outside the range and a stored day are reported without stopping (none of them is a missing day)."""
    new, problems = 0, []
    for day, rate in sorted(rows):
        if rate is None:
            continue                                   # no bulletin that day: no row, nothing invented
        if not start <= day <= end:
            problems.append(f"{day}: outside the asked range {start}…{end}, not stored")
            continue
        if date.fromisoformat(day).weekday() >= 5:
            problems.append(f"{day}: a weekend day with a rate ({rate}), not stored")
            continue
        old = conn.execute("SELECT close FROM prices WHERE symbol=? AND date=?", (SYMBOL, day)).fetchone()
        if old:
            if abs(old[0] - rate) > 1e-9:
                problems.append(f"{day}: EVDS now says {rate}, stored {old[0]} — kept, not overwritten")
            continue
        failed = None
        if not PLAUSIBLE[0] < rate < PLAUSIBLE[1]:
            failed = f"{rate} is not a plausible USD/TRY rate"
        else:
            prev = conn.execute("SELECT close FROM prices WHERE symbol=? AND date<? ORDER BY date DESC LIMIT 1",
                                (SYMBOL, day)).fetchone()
            if prev and abs(rate / prev[0] - 1) > MAX_DAY_MOVE:
                failed = f"{rate} moves more than {MAX_DAY_MOVE:.0%} from {prev[0]}"
        if failed:
            problems.append(f"{day}: {failed}, not stored; later days are held until this day passes (asked again next run)")
            break
        conn.execute("INSERT INTO prices (symbol, date, close, adj_close, currency, source, created_at) "
                     "VALUES (?, ?, ?, ?, 'TRY', ?, ?)", (SYMBOL, day, rate, rate, SOURCE, created))
        new += 1
    return new, problems


def update(conn, get=None, now=None, key: str | None = None, span: tuple[str, str] | None = None) -> tuple[int, list[str]]:
    """One EVDS request; (new rows, problems). `span` given = an explicit range (the backfill), else the daily window."""
    get = get or inflation._get
    key = key if key is not None else os.environ.get("EVDS_API_KEY", "")
    if not key:
        return 0, ["no EVDS_API_KEY in .env (USD/TRY from TCMB is not fetched)"]
    span = span or window(conn, clock.today_local(now))
    if span is None:
        return 0, []
    url = evds_url(*span)
    request = {"url": url, "series": SERIES, "start": span[0], "end": span[1]}   # never the key
    try:
        text = get(url, {"key": key})
    except inflation.InflationError as exc:
        source_archive.record(ARCHIVE_SOURCE, ARCHIVE_KIND, request, None, ticker=SYMBOL, status="error", error=exc)
        return 0, [f"EVDS: {exc}"]
    # the answer as received (decoded text, UTF-8), before parsing; observed, not yet used
    record_id = source_archive.record(ARCHIVE_SOURCE, ARCHIVE_KIND, request, text.encode("utf-8"),
                                      representation="http_body_decoded", ticker=SYMBOL)
    try:
        rows = parse(text)
    except FxError as exc:
        return 0, [str(exc)]
    new, problems = store(conn, rows, span[0], span[1], clock.utc_iso(now))
    conn.commit()
    if new and record_id is not None:
        source_archive.use(record_id, role=ARCHIVE_ROLE)   # its rates became `prices` rows
    return new, problems


def main(argv: list[str]) -> int:
    from shared import db, notify, runlog

    def work(_run):
        conn = db.connect()
        try:
            new, problems = update(conn, span=BACKFILL if "--backfill" in argv else None)
        finally:
            conn.close()
        if problems:                                   # printed = reaches Telegram; silent when all is well
            return notify.message("USD/TRY (TCMB)", [f"New days stored: {new}", *problems])
        return f"USD/TRY (TCMB): {new} days stored ({BACKFILL[0]} … {BACKFILL[1]})" if "--backfill" in argv else None

    return runlog.job_main(JOB, work)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
