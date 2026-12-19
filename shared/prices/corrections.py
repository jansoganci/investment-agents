"""Later corrections to stored prices (Yahoo audit F-03). `prices` is never edited: a correction is a new row in
`price_corrections` and every reader uses the view `prices_effective`.

What is corrected, and by whose word:
  late fill            a close / dividend / split the answer has now and the stored day lacked   → applied at once
  weekend bar          a stored stock / future / currency bar dated Saturday or Sunday            → applied at once
  holiday bar          a GC=F bar the nightly job stored on a US market holiday (prices.HOLIDAY_RULE) → applied at once
  provider revision    a stored close that Yahoo now gives differently (also a date that slipped) → pending; applied when a
                       later day shows the same value, up to 5 % (dividends 25 %); a bigger gap waits for `--accept`
  event class          split / distribution / unverified, written by the analysis from the SEC counts → applied at once
A split ratio that differs is never changed on its own: it is reported and waits for `--accept`.
Running the same answer twice writes nothing new.

    uv run python -m shared.prices.corrections --symbol TRY=X [--range 2y] [--dry] [--accept]
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from shared import clock
from shared.prices import validate

TOL_REL = 5e-4          # a close within 0.05 % (and 0.01 for stocks) of the stored one is the same price
TOL_ABS = {"equity": 0.01, "future": 0.01, "crypto": 0.01, "rate": 0.005, "fx": 0.0}
AUTO_MAX = 0.05
DIVIDEND_MAX = 0.25


def _tol(symbol: str, value: float) -> float:
    return max(TOL_ABS[validate.kind(symbol)], TOL_REL * abs(value))


def _current(conn, symbol: str, day: str, field: str, base):
    row = conn.execute("SELECT value FROM price_corrections WHERE symbol=? AND date=? AND field=? AND status='applied' "
                       "ORDER BY id DESC LIMIT 1", (symbol, day, field)).fetchone()
    return row[0] if row else base


def _voided(conn, symbol: str, day: str) -> bool:
    return bool(_current(conn, symbol, day, "void", 0))


def _write(conn, symbol, day, field, value, status, reason, old, source, evidence, now, text=None):
    conn.execute(
        "INSERT INTO price_corrections (symbol, date, field, value, text, status, reason, old_value, source, evidence, "
        "observed_on, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (symbol, day, field, value, text, status, reason, old, source, evidence, clock.utc_iso(now)[:10], clock.utc_iso(now)))


def _seen(conn, symbol, day, field, value, tol, today):
    """The pending rows already holding this value: (seen today, seen on an earlier day)."""
    rows = conn.execute("SELECT value, observed_on FROM price_corrections WHERE symbol=? AND date=? AND field=? "
                        "AND status='pending'", (symbol, day, field)).fetchall()
    same = [r[1] for r in rows if r[0] is not None and abs(r[0] - value) <= tol]
    return today in same, any(d < today for d in same)


def reconcile(conn, symbol: str, rows: dict, divs: dict, splits: dict, now=None, dry: bool = False,
              accept: bool = False, tz: str | None = None) -> list[dict]:
    """Compare a validated answer with what is stored. Returns every proposal with its action; writes unless `dry`.
    A day that has not closed yet (exchange time `tz`) is never touched, even if a row for it is already stored."""
    from shared.prices import HOLIDAY_RULE, _closed, no_session
    today = clock.utc_iso(now)[:10]

    def closed(day):
        return _closed(day, tz, now, symbol)
    out: list[dict] = []

    def propose(day, field, old, new, reason, action, rel=None):
        out.append({"symbol": symbol, "date": day, "field": field, "old": old, "new": new, "reason": reason,
                    "action": action, "relative": rel})
        return action

    def write(day, field, new, status, reason, old, evidence=""):
        if not dry:
            _write(conn, symbol, day, field, new, status, reason, old, "yahoo", evidence, now)

    base = {d: {"close": c, "adj_close": a, "dividend": dv, "split_ratio": sp} for d, c, a, dv, sp in conn.execute(
        "SELECT date, close, adj_close, dividend, split_ratio FROM prices WHERE symbol=?", (symbol,))}
    kind = validate.kind(symbol)
    # 1 weekend bars that are stored (rule: no bell on Saturday or Sunday, except crypto)
    if kind != "crypto":
        for day, b in sorted(base.items()):
            if (b["close"] is not None and date.fromisoformat(day).weekday() >= 5 and closed(day)
                    and not _voided(conn, symbol, day)):
                propose(day, "void", b["close"], None, "weekend_bar", "applied")
                write(day, "void", 1, "applied", "weekend_bar", b["close"], "weekend date")
    # 1b holiday bars stored by the nightly job for a symbol with a holiday rule (GC=F); the older loaded history is left alone
    since = HOLIDAY_RULE.get(symbol)
    if since:
        for day, b in sorted(base.items()):
            if (day >= since and b["close"] is not None and no_session(symbol, day) and closed(day)
                    and not _voided(conn, symbol, day)):
                propose(day, "void", b["close"], None, "holiday_bar", "applied")
                write(day, "void", 1, "applied", "holiday_bar", b["close"], "US market holiday")
    for day in sorted(set(rows) | set(divs) | set(splits)):
        b = base.get(day)
        if b is None or not closed(day) or _voided(conn, symbol, day):
            continue  # an open day is left alone; a day that is not stored is inserted by `store`; a removed day stays removed
        if day in rows:
            close, adj = rows[day]
            old = _current(conn, symbol, day, "close", b["close"])
            if old is None:
                propose(day, "close", None, close, "late_fill", "applied")
                write(day, "close", close, "applied", "late_fill", None)
                if adj is not None and b["adj_close"] is None:
                    write(day, "adj_close", adj, "applied", "late_fill", None)
            if adj is not None and old is not None and _current(conn, symbol, day, "adj_close", b["adj_close"]) is None:
                propose(day, "adj_close", None, adj, "late_fill", "applied")
                write(day, "adj_close", adj, "applied", "late_fill", None)
            if old is not None and abs(close - old) > _tol(symbol, old):
                rel = abs(close / old - 1)
                near = [n for n in (_neighbour(rows, day, -1), _neighbour(rows, day, 1)) if n is not None]
                reason = "wrong_date" if any(abs(old - n) <= _tol(symbol, n) for n in near) else "provider_revision"
                seen_today, seen_before = _seen(conn, symbol, day, "close", close, _tol(symbol, close), today)
                if accept or (seen_before and rel <= AUTO_MAX + 1e-9):
                    propose(day, "close", old, close, reason, "applied", rel)
                    write(day, "close", close, "applied", reason, old, f"{rel:.4%}")
                    adj_old = _current(conn, symbol, day, "adj_close", b["adj_close"])
                    if adj_old is not None:
                        write(day, "adj_close", adj_old * close / old, "applied", reason, adj_old, "scaled with the close")
                elif seen_today:
                    propose(day, "close", old, close, reason, "pending (seen today)", rel)
                else:
                    propose(day, "close", old, close, reason, "pending" if rel <= AUTO_MAX + 1e-9 else "review (large)", rel)
                    write(day, "close", close, "pending", reason, old, f"{rel:.4%}")
        if day in divs:
            old = _current(conn, symbol, day, "dividend", b["dividend"])
            new = divs[day]
            if old is None:
                propose(day, "dividend", None, new, "late_fill", "applied")
                write(day, "dividend", new, "applied", "late_fill", None)
            elif abs(new - old) > max(1e-6, 0.01 * old):
                rel = abs(new / old - 1)
                seen_today, seen_before = _seen(conn, symbol, day, "dividend", new, 1e-6, today)
                if accept or (seen_before and rel <= DIVIDEND_MAX):
                    propose(day, "dividend", old, new, "provider_revision", "applied", rel)
                    write(day, "dividend", new, "applied", "provider_revision", old)
                elif not seen_today:
                    propose(day, "dividend", old, new, "provider_revision", "pending", rel)
                    write(day, "dividend", new, "pending", "provider_revision", old)
        if day in splits:
            old = _current(conn, symbol, day, "split_ratio", b["split_ratio"])
            new = splits[day]
            if old is None:
                propose(day, "split_ratio", None, new, "late_fill", "applied")
                write(day, "split_ratio", new, "applied", "late_fill", None)
            elif abs(new / old - 1) > 1e-6:
                seen_today, _ = _seen(conn, symbol, day, "split_ratio", new, 1e-6, today)
                if accept:
                    propose(day, "split_ratio", old, new, "provider_revision", "applied")
                    write(day, "split_ratio", new, "applied", "provider_revision", old)
                elif not seen_today:
                    propose(day, "split_ratio", old, new, "provider_revision", "review (never automatic)")
                    write(day, "split_ratio", new, "pending", "provider_revision", old)
    if not dry:
        conn.commit()
    return out


def _neighbour(rows: dict, day: str, step: int):
    d = date.fromordinal(date.fromisoformat(day).toordinal() + step)
    for _ in range(4):  # skip a weekend
        hit = rows.get(d.isoformat())
        if hit:
            return hit[0]
        d = date.fromordinal(d.toordinal() + step)
    return None


def record_classes(conn, symbol: str, classes: dict, evidence: str = "SEC share counts", now=None) -> int:
    """Store the class of each split event the analysis judged. Idempotent: an unchanged class writes nothing."""
    written = 0
    for day, text in sorted(classes.items()):
        base = conn.execute("SELECT 1 FROM prices WHERE symbol=? AND date=? AND split_ratio IS NOT NULL",
                            (symbol, day)).fetchone()
        if not base:
            continue
        row = conn.execute("SELECT text FROM price_corrections WHERE symbol=? AND date=? AND field='event_class' "
                           "AND status='applied' ORDER BY id DESC LIMIT 1", (symbol, day)).fetchone()
        if row and row[0] == text:
            continue
        _write(conn, symbol, day, "event_class", None, "applied", "event_class", None, "sec", evidence, now, text=text)
        written += 1
    if written:
        conn.commit()
    return written


def effective_splits(conn, symbol: str, with_distributions: bool = False) -> list[tuple[str, float]]:
    """Split events as readers should see them. `with_distributions` returns Yahoo's raw list (the analysis classifies it)."""
    if with_distributions:
        rows = conn.execute("SELECT date, COALESCE((SELECT c.value FROM price_corrections c WHERE c.symbol=p.symbol AND "
                            "c.date=p.date AND c.field='split_ratio' AND c.status='applied' ORDER BY c.id DESC LIMIT 1), "
                            "p.split_ratio) FROM prices p WHERE symbol=? ORDER BY date", (symbol,)).fetchall()
        return [(d, r) for d, r in rows if r is not None]
    return [(d, r) for d, r in conn.execute(
        "SELECT date, split_ratio FROM prices_effective WHERE symbol=? AND split_ratio IS NOT NULL ORDER BY date", (symbol,))]


def main(argv=None) -> int:
    from shared import db
    from shared.prices import parse_answer, store, yahoo
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--range", default="2y")
    ap.add_argument("--dry", action="store_true", help="print the proposals, write nothing")
    ap.add_argument("--accept", action="store_true", help="apply every pending difference now (my decision)")
    args = ap.parse_args(argv)
    if args.dry:  # read-only: no write, no database upgrade
        conn = db.connect_readonly()
        have, need = db.version(conn), db.migrations.latest()
        if have < need:
            conn.close()
            print(f"The database is at version {have}, this code needs {need}. A dry run does not upgrade it. "
                  "Upgrade first (any normal job does it, with a copy saved before) and run this again.", file=sys.stderr)
            return 2
    else:
        conn = db.connect()
    try:
        raw = yahoo.chart(args.symbol, args.range, "1d")
        tz = (raw.get("meta") or {}).get("exchangeTimezoneName")
        rows, divs, splits, rejects, _ = parse_answer(conn, args.symbol, raw)
        if args.dry:
            proposals = reconcile(conn, args.symbol, rows, divs, splits, dry=True, accept=args.accept, tz=tz)
        else:
            store(conn, args.symbol, raw)  # days that are missing are inserted, differences go through the rules
            proposals = reconcile(conn, args.symbol, rows, divs, splits, accept=args.accept, tz=tz) if args.accept else []
    finally:
        conn.close()
    counts: dict = {}
    for p in proposals:
        counts[(p["field"], p["reason"], p["action"])] = counts.get((p["field"], p["reason"], p["action"]), 0) + 1
    for key, n in sorted(counts.items()):
        print(n, *key)
    print(f"{len(proposals)} proposals, {len(rejects)} rejected rows" + (" (dry run: nothing written)" if args.dry else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
