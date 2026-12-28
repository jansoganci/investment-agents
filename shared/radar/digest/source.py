"""Reading for the digest. SQLite itself refuses every table and column outside `READS`: an article's text, the stocks I hold
and every portfolio table cannot reach the message."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from shared import clock
from shared import db as dbmod

ALL = None                                  # every column of the table
READS = {
    "articles": {"id", "url", "site", "title", "published_at", "tags", "sentence", "companies", "text_missing", "created_at"},
    "tags": {"tag", "kind", "maps_to", "us_listed", "status"},
    "runs": {"id", "job", "started_at", "ended_at", "status"},          # not `error`: provider text may hold anything
    "eye_scans": ALL,
    "eye_processing": ALL,
    "eye_recovery": {"stage", "article_id", "tag", "status"},
    "radar_enrichments": {"id", "article_id", "status", "reason", "created_at", "article_kind"},
    "radar_claims": ALL,
    "radar_events": ALL,
    "radar_event_claims": ALL,
    "radar_ai_pauses": ALL,
    "radar_mappings": ALL,                  # not on main yet (PR #84); its readers apply my name decisions
    "prices_effective": {"symbol", "date", "close"},
    "prices": {""},                         # "" = the table is touched, no column read: what flattening the view asks
    "price_corrections": {""},
    "sqlite_master": ALL,
}


def _authorizer(action, table, column, _database, inside):
    if action == sqlite3.SQLITE_READ:
        if inside == "prices_effective":    # the view's own reads of `prices` and `price_corrections`
            return sqlite3.SQLITE_OK
        allowed = READS.get(table, ())
        return sqlite3.SQLITE_OK if allowed is ALL or column in allowed else sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_TRANSACTION):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect() -> sqlite3.Connection:
    conn = dbmod.connect_readonly()
    version = dbmod.version(conn)           # asked before the authorizer: it refuses PRAGMA
    if version < 24:
        conn.close()
        raise RuntimeError(f"the database is at version {version}; the digest needs 24. Run: uv run python -m shared.db upgrade")
    conn.set_authorizer(_authorizer)
    return conn


def moment(text: str | None) -> datetime | None:
    """A stored time, or None when it is missing or unreadable."""
    try:
        found = datetime.fromisoformat(str(text or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Window:
    """One digest day: from the delivery time of the day before to the delivery time of the day, so no article falls between
    two digests. Scans are counted by their Istanbul day."""

    day: str
    start: datetime
    end: datetime                           # earlier than the delivery time when the digest is asked before it

    def holds(self, stamp: str | None) -> bool:
        at = moment(stamp)
        return at is not None and self.start < at <= self.end

    def back(self, days: int) -> "Window":
        shift = timedelta(days=days)
        end = cutoff_of(self.day, self.start.astimezone(clock.LOCAL).strftime("%H:%M")) - shift
        return Window((date.fromisoformat(self.day) - shift).isoformat(), end - timedelta(days=1), end)


def cutoff_of(day: str, delivery_time: str) -> datetime:
    hour, minute = (int(part) for part in delivery_time.split(":"))
    return datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=clock.LOCAL).astimezone(timezone.utc)


def window(day: str, delivery_time: str, now: datetime) -> Window:
    cutoff = cutoff_of(day, delivery_time)
    return Window(day, cutoff - timedelta(days=1), min(cutoff, now))


@dataclass(frozen=True)
class Article:
    id: int
    url: str
    site: str
    title: str
    published_at: str | None
    created_at: str
    tags: tuple
    companies: tuple
    sentence: str | None
    text_missing: bool


def _names(value: str | None) -> tuple:
    try:
        data = json.loads(value or "[]")
    except ValueError:
        return ()
    return tuple(n for n in data if isinstance(n, str) and n.strip()) if isinstance(data, list) else ()


def articles(conn, start: datetime, end: datetime) -> list[Article]:
    """Articles first saved after `start` and up to `end`, oldest first."""
    out = []
    for row in conn.execute("SELECT id, url, site, title, published_at, created_at, tags, companies, sentence, text_missing "
                            "FROM articles WHERE created_at > ? AND created_at <= ? ORDER BY id",
                            (clock.utc_iso(start), clock.utc_iso(end))):
        out.append(Article(row[0], row[1], row[2], row[3] or "", row[4], row[5], _names(row[6]), _names(row[7]), row[8],
                           bool(row[9])))
    return out
