"""The records of the window, built from the database.

Reading is enforced by an SQLite authorizer: any table or column outside `READS` is refused by SQLite itself. An article's text
(`full_text`), the companies I hold and every portfolio table are outside it."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import urllib.parse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from shared import clock, config
from shared import db as dbmod
from shared.radar import contract

READS = {
    "articles": {"id", "url", "site", "title", "published_at", "tags", "sentence", "companies", "text_missing", "created_at"},
    "tags": {"tag", "kind", "maps_to", "us_listed", "status"},
    "eye_scans": {"site", "outcome", "created_at", "intended_date"},
    "radar_translations": {"input_hash", "lang", "text"},
    "radar_translation_log": {"input_hash", "status"},
}

DEFAULTS = {"window_days": 90, "batch_size": 25}
TRY_WEIGHT = {"started": 1, "not_sent": -1, "interrupted": -1}      # how a translation log row changes the tries used
AI_DEFAULTS = {"monthly_max_usd": 0}                                  # one ceiling for all of Radar's paid AI calls
CODEX_DEFAULTS = {"usage_confirmed": False, "command": "codex", "home": None, "model": None, "effort": "medium",
                  "timeout_seconds": 600}
ENRICH_DEFAULTS = {"enabled": False, "executor": "none", "since": None, "per_run_max": 120, "per_day_max": 250,
                   "max_calls_per_run": 30, "batch_size": 5, "batch_max_chars": 60_000, "max_tokens": 16000,
                   "link_max_tokens": 4000, "max_input_chars": 30000, "max_attempts": 3, "hours_between": 20,
                   "link_window_days": 14, "link_max_candidates": 5, "quota_wait_hours": 4}
TRANSLATION_DEFAULTS = {"enabled": False, "per_day_max": 600, "per_run_max": 200, "batch_size": 10,
                        "max_tokens": 16000, "max_attempts": 3, "hours_between": 20}
SYNC_DEFAULTS = {"enabled": False, "targets": {}, "max_batch_bytes": 200_000, "daily_write_limit": 20_000,
                 "daily_request_limit": 500, "token_expires": None, "wait_for_eye_minutes": 45}


def cfg() -> dict:
    radar = config.settings().get("radar") or {}
    out = {key: radar.get(key, value) for key, value in DEFAULTS.items()}
    out["ai"] = {**AI_DEFAULTS, **(radar.get("ai") or {})}
    out["enrich"] = {**ENRICH_DEFAULTS, **(radar.get("enrich") or {})}
    out["enrich"]["codex"] = {**CODEX_DEFAULTS, **(out["enrich"].get("codex") or {})}
    out["translation"] = {**TRANSLATION_DEFAULTS, **(radar.get("translation") or {})}
    out["sync"] = {**SYNC_DEFAULTS, **(radar.get("sync") or {})}
    return out


def _authorizer(action, arg1, arg2, *_):
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_OK if arg2 in READS.get(arg1, ()) else sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect() -> sqlite3.Connection:
    """A connection that can read the listed columns and nothing else."""
    conn = dbmod.connect_readonly()
    conn.set_authorizer(_authorizer)
    return conn


def item_id(url: str) -> str:
    """Stable for one article on every machine: the same hash the Eye's scan records use (`scanlog.url_key`)."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def plain_url(url: str) -> str:
    """Scheme, host and path only."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    path = urllib.parse.quote(parts.path, safe="/%!$&'()*+,;=:@-._~")      # a space or a Turkish letter is encoded
    return urllib.parse.urlunsplit((parts.scheme, f"{host}:{parts.port}" if parts.port else host, path, "", ""))


def sentence_hash(sentence: str) -> str:
    """The key of a translation: the English sentence with its spacing normalised."""
    return hashlib.sha256(" ".join(sentence.split()).encode("utf-8")).hexdigest()


def _cut(text, limit: int) -> str | None:
    text = " ".join(str(text or "").split())
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _moment(text: str | None) -> datetime | None:
    """A stored time, or None when it is missing or unreadable (the Eye keeps a date it cannot parse as the page wrote it)."""
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def window_day(published: str | None, created: str | None) -> str:
    """The Istanbul day that decides whether an article is in the window: publication, else when it was first saved."""
    return clock.today_local(_moment(published) or _moment(created) or clock.now_utc())


def _names(value: str | None) -> list[str]:
    try:
        data = json.loads(value or "[]")
    except ValueError:
        return []
    return [name for name in data if isinstance(name, str) and name.strip()] if isinstance(data, list) else []


def entity_of(name: str, tag: dict) -> tuple[str, str, bool | None] | None:
    """(type, key, us_listed) of a confirmed tag, or None. The same mapping the Counter uses, plus regions."""
    kind = tag["kind"]
    if kind == "company":
        if tag["us_listed"] == 1 and tag["maps_to"]:
            return "company", tag["maps_to"].upper(), True
        if tag["us_listed"] == 0:
            return "company", tag["maps_to"] or name, False
    elif kind in ("commodity", "sector") and tag["maps_to"]:
        return kind, tag["maps_to"], None
    elif kind == "region":
        return "region", name, None
    return None


def _entities(names: list[str], known: dict) -> list[dict]:
    found: dict[tuple, str] = {}
    for name in names:
        tag = known.get(name)
        if tag is None or tag["status"] != "confirmed":
            continue                      # not classified yet, or waiting for /tag: not shown as a fact
        entity = entity_of(name, tag)
        if entity is None:
            continue
        kind, key, us = entity
        key = _cut(key, contract.MAX_NAME)
        label = key if kind in ("commodity", "sector") else _cut(name, contract.MAX_NAME)
        ident = (kind, key, us)           # a US ticker and the same letters abroad are two companies
        found[ident] = min(label, found.get(ident, label))
    rows = [{"type": kind, "key": key, "label": label, "us_listed": us}
            for (kind, key, us), label in sorted(found.items(), key=lambda kv: (kv[0][0], kv[0][1], str(kv[0][2])))]
    return rows[: contract.MAX_ENTITIES]


@dataclass
class View:
    window: dict                  # {"days", "from", "to"}
    items: dict                   # id → item record, newest first
    days: dict                    # day key → day record
    item_days: dict               # id → window day, for EVERY article (also outside the window)
    record_days: dict             # ("item"|"day", key) → window day of a record in the view


def build(conn: sqlite3.Connection, now: datetime | None = None) -> View:
    settings = cfg()
    max_attempts = settings["translation"]["max_attempts"]
    to_day = clock.today_local(now)
    from_day = (date.fromisoformat(to_day) - timedelta(days=settings["window_days"] - 1)).isoformat()

    known = {r[0]: {"kind": r[1], "maps_to": r[2], "us_listed": r[3], "status": r[4]}
             for r in conn.execute("SELECT tag, kind, maps_to, us_listed, status FROM tags")}
    turkish = dict(conn.execute("SELECT input_hash, text FROM radar_translations WHERE lang = 'tr'"))
    tries: Counter = Counter()
    for digest, status in conn.execute("SELECT input_hash, status FROM radar_translation_log"):
        tries[digest] += TRY_WEIGHT.get(status, 0)

    rows, item_days = [], {}
    for (url, site, title, published, tags, sentence, companies, missing, created) in conn.execute(
            "SELECT url, site, title, published_at, tags, sentence, companies, text_missing, created_at FROM articles"):
        published_at, first_seen = _moment(published), _moment(created) or clock.now_utc()
        of_window = window_day(published, created)
        key = item_id(url)
        item_days[key] = of_window
        if of_window < from_day:
            continue
        english = _cut(sentence, contract.MAX_SUMMARY)
        translated = None
        if english is None:
            status = "none"
        else:
            digest = sentence_hash(sentence)
            translated = turkish.get(digest)
            status = "ready" if translated else "failed" if tries[digest] >= max_attempts > 0 else "pending"
        own = [n for n in (_cut(t, contract.MAX_NAME) for t in _names(tags)) if n][: contract.MAX_TAGS]
        rows.append((of_window, clock.utc_iso(published_at or first_seen), {
            "id": key,
            "source": site,
            "url": plain_url(url),
            "title": _cut(title, contract.MAX_TITLE),
            "published_at": clock.utc_iso(published_at) if published_at else None,
            "first_seen_at": clock.utc_iso(first_seen),
            "day": of_window if published_at else None,
            "text_status": "cut" if missing else "full",
            "summary_status": status,
            "summary_en": english,
            "summary_tr": _cut(translated, contract.MAX_SUMMARY),
            "tags": own,
            "entities": _entities(_names(tags) + _names(companies), known),
        }))
    rows.sort(key=lambda r: (r[1], r[2]["id"]), reverse=True)
    items = {r[2]["id"]: r[2] for r in rows}

    scans: dict = defaultdict(Counter)
    for site, outcome, created, intended in conn.execute("SELECT site, outcome, created_at, intended_date FROM eye_scans"):
        day = intended or clock.today_local(_moment(created))
        if day >= from_day:
            scans[day][(site, outcome)] += 1

    grouped: dict = defaultdict(list)
    newest_undated = None
    for of_window, _, item in rows:
        grouped[item["day"] or contract.UNKNOWN_DAY].append(item)
        if item["day"] is None:
            newest_undated = max(newest_undated or of_window, of_window)

    days, record_days = {}, {("item", r[2]["id"]): r[0] for r in rows}
    for day in sorted(set(grouped) | set(scans)):       # a day with neither is unknown, not zero: it has no record
        of_day = grouped.get(day, [])
        sources = Counter(item["source"] for item in of_day)
        entities = Counter((e["type"], e["key"], e["us_listed"]) for item in of_day for e in item["entities"])
        days[day] = {
            "day": day,
            "items": len(of_day),
            "by_source": [{"source": s, "items": n} for s, n in sorted(sources.items())],
            "by_entity": [{"type": t, "key": k, "us_listed": us, "items": n}
                          for (t, k, us), n in sorted(entities.items(), key=lambda kv: (kv[0][0], kv[0][1], str(kv[0][2])))],
            "scans": [{"source": s, "outcome": o, "count": n} for (s, o), n in sorted(scans.get(day, {}).items())],
        }
        record_days[("day", day)] = newest_undated if day == contract.UNKNOWN_DAY else day

    window = {"days": settings["window_days"], "from": from_day, "to": to_day}
    return View(window, items, days, item_days, record_days)


def health(conn: sqlite3.Connection, current: View) -> dict:
    """How fresh the feed is: each source's last scan, and how many sentences still wait for Turkish."""
    latest: dict = {}
    for site, outcome, created in conn.execute("SELECT site, outcome, created_at FROM eye_scans"):
        at = _moment(created)
        name = _cut(site, contract.MAX_NAME)
        if name and outcome in contract.SCAN_OUTCOMES and at and (name not in latest or at >= latest[name][0]):
            latest[name] = (at, outcome)
    return {"sources": [{"source": name, "last_scan_at": clock.utc_iso(at), "outcome": outcome}
                        for name, (at, outcome) in sorted(latest.items())][: contract.MAX_SOURCES],
            "pending_translations": sum(item["summary_status"] == "pending" for item in current.items.values())}
