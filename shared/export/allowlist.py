"""What the export may read and what it may write (EXPORT_PLAN 2 and 4). Reading is enforced by an SQLite authorizer: any other table
or column is refused by SQLite itself. Writing is checked field by field before a file is written."""

from __future__ import annotations

import sqlite3

# table → columns the export may read. Never: holdings, other_assets, snapshots, valuations, stocks.in_portfolio, counts.points …
READS = {
    "runs": {"job", "started_at", "ended_at", "status"},
    "counts": {"id", "run_at", "kind", "key", "label", "posts_7d", "rank", "has_card"},
    "stocks": {"id", "ticker", "grade", "status"},
    "tags": {"tag", "maps_to", "exchange", "status"},
    "card_entries": {"id", "stock_id", "date", "grade"},
}

TOP_FIELDS = ("schema", "sample", "week", "status", "final", "backfilled", "run_at", "window_from", "window_to", "generated_at",
              "sources", "rows")
ROW_FIELDS = ("kind", "key", "ticker", "exchange", "label", "posts_7d", "rank", "has_card", "grade", "status", "source")
INDEX_FIELDS = ("schema", "sample", "latest", "generated_at", "weeks")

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
