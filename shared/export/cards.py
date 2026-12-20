"""The card files for Decision Desk's "Ajan" page: one line per stock card, written per ISO week (`cards/YYYY-Www.json`, same week,
`final` and `backfilled` rules as `candidates/`) plus `cards/latest.json`, an exact copy of the newest weekly card file
(decision-desk AJAN_PLANI.md "Veri sözleşmesi"; docs/EXPORT_CARDS_PLAN.md). Every card carries `missing`: the open missing-figure
questions (the Wednesday message's rule, without the holdings section). Reads only the columns in `allowlist.READS` (never
`in_portfolio`)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

from agents.analysis import card as analysis_card
from shared import clock, drive
from shared.export import allowlist, company, weeks

DROP_AFTER_DAYS = 28        # a question about a candidate the owner does not watch (shared/open_items.py)

LATEST_THESIS = """
SELECT CASE WHEN thesis_stage='new' OR (thesis_stage IS NULL AND moat_status IS NOT NULL AND thesis_status='intact')
            THEN NULL ELSE thesis_status END FROM card_entries
WHERE stock_id = ? AND record='fundamental' AND (thesis_stage='new' OR thesis_status IS NOT NULL)
ORDER BY date DESC, id DESC LIMIT 1
"""

# The open questions not answered by a user figure: the same rule as `agents.analysis.ask.pending`, with only the columns the
# export may read. If that rule changes, change this one too (EXPORT_CARDS_PLAN risk 3).
OPEN_MISSING = """
SELECT m.year, m.figure, m.created_at FROM missing_data m
WHERE m.stock_id = ? AND m.status = 'open'
  AND NOT EXISTS (SELECT 1 FROM financials f WHERE f.stock_id = m.stock_id AND f.figure = m.figure
                  AND f.period_end = m.year AND f.source = 'user' AND f.void = 0)
ORDER BY m.year, m.figure, m.id
"""

# Backfill: each column on its own, its last non-null value on or before the week's Sunday.
LAST_VALUE = "SELECT {col} FROM card_entries WHERE stock_id = ? AND record IN ('research','fundamental') AND date <= ? AND {col} IS NOT NULL ORDER BY date DESC, id DESC LIMIT 1"


def folder() -> Path:
    return drive.export_dir().parent / "cards"


def path(week: str | None = None) -> Path:
    return folder() / (f"{week}.json" if week else "latest.json")


def read(week: str | None = None) -> dict | None:
    p = path(week)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def written_weeks() -> list[str]:
    if not folder().is_dir():
        return []
    return sorted((p.stem for p in folder().glob("*.json") if weeks.WEEK_RE.match(p.stem)), key=weeks.monday)


def _missing(conn, sid: int, status: str, day: str) -> list[dict]:
    if status == "archived":
        return []
    limit = (date.fromisoformat(day) - timedelta(days=DROP_AFTER_DAYS)).isoformat()
    out = []
    for year, figure, created in conn.execute(OPEN_MISSING, (sid,)):
        since = (created or "")[:10]
        if status == "candidate" and since < limit:
            continue
        out.append({"figure": figure, "year": year, "since": since})
    return out


def _analysis(conn, sid: int, ticker: str) -> dict | None:
    """Only the fixed company projection is shared, independently of the Markdown publication flag."""
    rows = conn.execute(
        "SELECT date, grade, thesis_stage, company_audit, moat_status, thesis_status FROM card_entries "
        "WHERE stock_id=? AND record='fundamental' ORDER BY id", (sid,)).fetchall()
    if not rows:
        return None
    history = [{"date": day, "grade": grade} for day, grade, *_ in rows]
    _, _, stage, audit, moat_status, thesis = rows[-1]
    # Older first theses have a moat object and an automatic intact label. Never infer audit approval.
    if stage is None and moat_status is not None and thesis == "intact":
        stage = "new"
    review = {"stage": stage, "audit": audit, "moat_evidence": None,
              "comparison_start": None, "comparison_basis": None}
    result = {"grade_history": history, "price": None, "financials": None, "review": review, "comparison": None}
    path = drive.find_card(ticker)
    if not path or path.is_symlink() or path.parent.is_symlink():
        return result
    try:
        header, body = analysis_card.split(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return result
    if header.get("ticker") != ticker:
        return result
    last = analysis_card.last_fundamental(body)
    if not last or not isinstance(last[1], dict):
        return result
    day, data = last
    if history[-1] != {"date": day, "grade": data.get("grade")}:
        return result
    price = company.obj(data.get("price"))
    if (allowlist.valid_close(price.get("price")) and allowlist.iso_day(price.get("as_of"))
            and price["as_of"] <= day):
        result["price"] = {"value": price["price"], "as_of": price["as_of"]}
    moat = conn.execute(
        "SELECT date, moat_customer, moat_kind, moat_status, moat_reason FROM card_entries "
        "WHERE stock_id=? AND record='fundamental' AND moat_status IS NOT NULL "
        "AND moat_customer IS NOT NULL AND moat_kind IS NOT NULL ORDER BY id DESC LIMIT 1", (sid,)).fetchone()
    if moat:
        review["moat_evidence"] = moat[4]
    f = company.project(data, moat[:4] if moat else None, result["price"] is not None, analysis_card.closed_warnings(body), schema=7)
    ci = company.obj(company.obj(data.get("measures")).get("capital_intensity"))
    if (f["capex_change_3y_points"] is not None and ci.get("comparison_end") == f["period_end"]
            and company.matched_period(ci.get("comparison_start"), f["period_end"], ci.get("comparison_basis"))):
        review.update(comparison_start=ci["comparison_start"], comparison_basis=ci["comparison_basis"])
    else:
        # Old cards may compare an annual base with a newer TTM. Keep the ratio only.
        f["capex_change_3y_points"] = None
        if f["warnings"]:
            f["warnings"] = [w for w in f["warnings"] if w != "capex_rising"]
    result["financials"] = f
    result["comparison"] = data.get("comparison")
    return result


def _live(conn, now: datetime) -> list[dict]:
    day = clock.today_local(now)
    cards = []
    for sid, ticker, company, exchange, sector, status, grade, lynch, last in conn.execute(
            "SELECT id, ticker, company, exchange, sector, desk_status, grade, lynch_type, "
            "(SELECT date FROM card_entries WHERE stock_id=stocks.id AND record IN ('fundamental','research') "
            "ORDER BY id DESC LIMIT 1) FROM stocks ORDER BY ticker, id"):
        thesis = conn.execute(LATEST_THESIS, (sid,)).fetchone()
        cards.append({"ticker": ticker, "company": company, "exchange": exchange, "sector": sector, "status": status,
                      "grade": grade, "lynch_type": lynch, "thesis_status": thesis[0] if thesis else None, "last_entry": last,
                      "missing": _missing(conn, sid, status, day), "analysis": _analysis(conn, sid, ticker)})
    return cards


def _backfill(conn, week: str) -> list[dict]:
    sunday = weeks.sunday(week).isoformat()
    cards = []
    for sid, ticker, company, exchange, sector in conn.execute(
            "SELECT id, ticker, company, exchange, sector FROM stocks ORDER BY ticker, id"):
        last = conn.execute("SELECT max(date) FROM card_entries WHERE stock_id = ? AND record IN ('research','fundamental') AND date <= ?", (sid, sunday)).fetchone()[0]
        if last is None:
            continue
        value = {}
        for col in ("grade", "lynch_type", "thesis_status"):
            row = conn.execute(LAST_VALUE.format(col=col), (sid, sunday)).fetchone()
            value[col] = row[0] if row else None
        cards.append({"ticker": ticker, "company": company, "exchange": exchange, "sector": sector, "status": None,
                      "grade": value["grade"], "lynch_type": value["lynch_type"], "thesis_status": value["thesis_status"],
                      "last_entry": last[:10], "missing": None})
    return cards


def build(conn, week: str, final: bool, backfilled: bool = False, now: datetime | None = None) -> dict:
    now = now or clock.now_utc()
    cards = _backfill(conn, week) if backfilled else _live(conn, now)
    doc = {"schema": 1 if backfilled else 7, "sample": False, "week": week, "final": final, "backfilled": backfilled,
           "generated_at": clock.utc_iso(now), "cards": cards}
    allowlist.check_cards(doc)
    return doc


def _put(p: Path, doc: dict) -> None:
    from shared.export.write import _put as put

    put(p, doc)


def write(doc: dict) -> bool:
    """Writes the week's card file, then latest.json. False (nothing written) when the week is already final, or when its cards
    are the same as the file's (so `generated_at` alone never makes a new commit)."""
    allowlist.check_cards(doc)
    old = read(doc["week"])
    if old is not None and (old.get("final") is True or (old.get("schema") == doc["schema"] and old.get("cards") == doc["cards"] and old.get("final") == doc["final"])):
        refresh()
        return False
    _put(path(doc["week"]), doc)
    refresh()
    return True


def refresh() -> None:
    """latest.json = the newest weekly card file, byte for byte the same document; untouched when already the same."""
    found = written_weeks()
    if not found:
        return
    newest = read(found[-1])
    if read() != newest:
        _put(path(), newest)


def export(conn, week: str, final: bool, now: datetime | None = None) -> bool:
    return write(build(conn, week, final, now=now))
