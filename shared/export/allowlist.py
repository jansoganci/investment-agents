"""What the export may read and what it may write (EXPORT_PLAN 2 and 4). Reading is enforced by an SQLite authorizer: any other table
or column is refused by SQLite itself. Writing is checked field by field before a file is written."""

from __future__ import annotations

import math
import sqlite3
from datetime import date

from shared.export.weeks import WEEK_RE

# table → columns the export may read. Never: holdings, other_assets, snapshots, valuations, stocks.in_portfolio, counts.points …
READS = {
    "runs": {"job", "started_at", "ended_at", "status"},
    "counts": {"id", "run_at", "kind", "key", "label", "posts_7d", "rank", "has_card"},
    "stocks": {"id", "ticker", "company", "exchange", "sector", "grade", "lynch_type", "desk_status"},
    "tags": {"tag", "maps_to", "exchange", "status"},
    "card_entries": {"id", "stock_id", "record", "date", "grade", "lynch_type", "thesis_status",
                     "moat_customer", "moat_kind", "moat_status", "thesis_stage", "company_audit", "moat_reason"},
    "missing_data": {"id", "stock_id", "year", "figure", "status", "created_at"},
    "financials": {"stock_id", "figure", "period_end", "source", "void"},
}

TOP_FIELDS = ("schema", "sample", "week", "status", "final", "backfilled", "run_at", "window_from", "window_to", "generated_at",
              "sources", "rows")
ROW_FIELDS = ("kind", "key", "ticker", "exchange", "label", "posts_7d", "rank", "has_card", "grade", "status", "source")
INDEX_FIELDS = ("schema", "sample", "latest", "generated_at", "weeks")

CARDS_TOP = ("schema", "sample", "week", "final", "backfilled", "generated_at", "cards")
CARD_FIELDS = ("ticker", "company", "exchange", "sector", "status", "grade", "lynch_type", "thesis_status", "last_entry", "missing")
MISSING_FIELDS = ("figure", "year", "since")
LYNCH_TYPES = {None, "fast_grower", "stalwart", "slow_grower", "cyclical", "unprofitable", "turnaround", "asset_play"}
THESIS = {None, "intact", "watch", "broken"}

KINDS = {"stock", "non_us", "commodity", "sector"}
STATUSES = {"ok", "empty", "no_run"}
GRADES = {None, "solid", "mid", "weak", "unclear"}
STOCK_STATUSES = {None, "candidate", "watching", "archived"}


class ExportError(Exception):
    pass


def authorizer(action, arg1, arg2, *_):
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_OK if arg2 in READS.get(arg1, ()) else sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _need(cond: bool, what: str) -> None:
    if not cond:
        raise ExportError(f"export refused: {what}")


def check(doc: dict) -> None:
    """Raises ExportError when the weekly document is not exactly the contract."""
    _need(tuple(doc) == TOP_FIELDS, f"top-level fields {list(doc)}")
    _need(doc["schema"] == 1 and doc["sample"] is False, "schema / sample")
    _need(doc["status"] in STATUSES, f"status {doc['status']!r}")
    _need(isinstance(doc["final"], bool) and isinstance(doc["backfilled"], bool), "final / backfilled")
    if doc["status"] == "no_run":
        _need(doc["run_at"] is None and doc["window_from"] is None and doc["window_to"] is None, "no_run with a run time")
    else:
        _need(all(isinstance(doc[k], str) for k in ("run_at", "window_from", "window_to")), "run time missing")
    _need(doc["status"] == "ok" or doc["rows"] == [], f"{doc['status']} week with rows")
    _need(isinstance(doc["sources"], list) and all(isinstance(s, str) for s in doc["sources"]), "sources")
    for row in doc["rows"]:
        _need(tuple(row) == ROW_FIELDS, f"row fields {list(row)}")
        _need(row["kind"] in KINDS, f"kind {row['kind']!r}")
        _need(isinstance(row["key"], str) and row["key"] != "", "key")
        _need(isinstance(row["posts_7d"], int) and row["posts_7d"] >= 1, "posts_7d")
        _need(row["rank"] is None or (isinstance(row["rank"], int) and row["rank"] >= 1), "rank")
        _need(isinstance(row["has_card"], bool), "has_card")
        _need(row["grade"] in GRADES and row["status"] in STOCK_STATUSES, "grade / status")
        _need(isinstance(row["source"], str), "source")


def check_index(doc: dict) -> None:
    _need(tuple(doc) == INDEX_FIELDS, f"index fields {list(doc)}")
    _need(doc["schema"] == 1 and doc["sample"] is False and doc["latest"] == doc["weeks"][-1], "index content")


def iso_day(value) -> bool:
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def valid_close(value) -> bool:
    return type(value) in (int, float) and 0 < value < math.inf


def _check_analysis(data, backfilled: bool, schema: int) -> None:
    if data is None:
        return
    keys = {"price", "grade_history"}
    if schema >= 3:
        keys.add("financials")
    if schema >= 4:
        keys.add("review")
    if schema >= 5:
        keys.add("comparison")
    _need(not backfilled and isinstance(data, dict) and set(data) == keys, "analysis fields")
    if schema >= 3:
        from shared.export import company

        company.validate(data["financials"], data["price"] is not None, schema)
    if schema >= 4:
        company.check_review(data["review"], data["financials"])
    if schema >= 5:
        company.check_comparison(data["comparison"], data["financials"], schema)
    history = data["grade_history"]
    _need(isinstance(history, list) and history, "fundamental history")
    for row in history:
        _need(isinstance(row, dict) and set(row) == {"date", "grade"}, "history fields")
        _need(iso_day(row["date"]) and row["grade"] in tuple(GRADES), "history date or grade")
    price = data["price"]
    if price is not None:
        _need(isinstance(price, dict) and set(price) == {"value", "as_of"}, "price fields")
        _need(valid_close(price["value"]) and iso_day(price["as_of"])
              and price["as_of"] <= history[-1]["date"], "close or trading day")


def check_cards(doc: dict) -> None:
    """A card file, weekly or latest.json (decision-desk AJAN_PLANI.md; docs/EXPORT_CARDS_PLAN.md). Never a portfolio field."""
    from agents.analysis.ask import HELP

    _need(tuple(doc) == CARDS_TOP, f"cards fields {list(doc)}")
    _need(type(doc["schema"]) is int and doc["schema"] in (1, 2, 3, 4, 5, 6, 7) and doc["sample"] is False
          and isinstance(doc["generated_at"], str), "cards schema / sample")
    _need(isinstance(doc["week"], str) and WEEK_RE.match(doc["week"]) is not None, f"cards week {doc['week']!r}")
    _need(isinstance(doc["final"], bool) and isinstance(doc["backfilled"], bool), "cards final / backfilled")
    _need(isinstance(doc["cards"], list), "cards list")
    fields = CARD_FIELDS + ("analysis",) if doc["schema"] >= 2 else CARD_FIELDS
    for card in doc["cards"]:
        _need(isinstance(card, dict) and tuple(card) == fields, "card fields")
        if doc["schema"] >= 2:
            _check_analysis(card["analysis"], doc["backfilled"], doc["schema"])
        _need(isinstance(card["ticker"], str) and card["ticker"] != "", "card ticker")
        allowed = STOCK_STATUSES if doc["backfilled"] else STOCK_STATUSES - {None}
        _need(card["status"] in allowed, f"card status {card['status']!r}")
        _need(card["grade"] in GRADES and card["lynch_type"] in LYNCH_TYPES and card["thesis_status"] in THESIS,
              "card grade / lynch_type / thesis_status")
        for k in ("company", "exchange", "sector", "last_entry"):
            _need(card[k] is None or isinstance(card[k], str), f"card {k}")
        missing = card["missing"]
        _need(missing is None if doc["backfilled"] else isinstance(missing, list), "card missing")
        for item in missing or []:
            _need(isinstance(item, dict) and tuple(item) == MISSING_FIELDS, f"missing fields {item!r}")
            _need(item["figure"] in HELP, f"missing figure {item['figure']!r}")
            _need(item["year"] is None or isinstance(item["year"], str), "missing year")
            _need(isinstance(item["since"], str), "missing since")

