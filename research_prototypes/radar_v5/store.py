"""Posts, their versions, their records and the links between them. Tried on a throwaway database only; the system's database and
its migrations do not know these tables.

    the same address with the same text    stored once
    the same address with another text     a new version; the older ones stay, with their records
    another address about the same event   both stay, and a link says why they belong together
    a record the gate holds back           stored with its reasons (`held`); `records` does not give it to another agent

Who reads a page a second time is not decided here: Eye does not, and keeps its present tasks."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date

from research_prototypes.radar_v5 import check, schema, score

DAYS = 3                       # two posts about one event are at most this far apart
TABLES = """
CREATE TABLE IF NOT EXISTS v5_posts (id INTEGER PRIMARY KEY, url TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS v5_versions (
    id INTEGER PRIMARY KEY, post_id INTEGER NOT NULL REFERENCES v5_posts (id), number INTEGER NOT NULL, text_hash TEXT NOT NULL,
    title TEXT NOT NULL, text TEXT NOT NULL, published_at TEXT NOT NULL, seen_at TEXT NOT NULL, UNIQUE (post_id, number));
CREATE TABLE IF NOT EXISTS v5_records (
    id INTEGER PRIMARY KEY, version_id INTEGER NOT NULL REFERENCES v5_versions (id), schema INTEGER NOT NULL, position INTEGER NOT NULL,
    record TEXT NOT NULL, held TEXT, UNIQUE (version_id, schema, position));
CREATE TABLE IF NOT EXISTS v5_answers (version_id INTEGER NOT NULL, schema INTEGER NOT NULL, PRIMARY KEY (version_id, schema));
CREATE TABLE IF NOT EXISTS v5_links (
    first INTEGER NOT NULL REFERENCES v5_records (id), second INTEGER NOT NULL REFERENCES v5_records (id), why TEXT NOT NULL,
    PRIMARY KEY (first, second), CHECK (first < second));
"""


def create(conn: sqlite3.Connection) -> None:
    conn.executescript(TABLES)


def save_post(conn, url: str, title: str, text: str, published_at: str, seen_at: str) -> tuple[int, str]:
    """(version id, "new" | "same" | "changed"). Spaces and typographic quotes alone are no change."""
    digest = hashlib.sha256(f"{check.plain(title)}\n{check.plain(text)}".encode()).hexdigest()
    with conn:
        conn.execute("INSERT OR IGNORE INTO v5_posts (url) VALUES (?)", (url,))
        post = conn.execute("SELECT id FROM v5_posts WHERE url = ?", (url,)).fetchone()[0]
        last = conn.execute("SELECT id, number, text_hash FROM v5_versions WHERE post_id = ? ORDER BY number DESC LIMIT 1", (post,)).fetchone()
        if last and last[2] == digest:
            return last[0], "same"
        new = conn.execute("INSERT INTO v5_versions (post_id, number, text_hash, title, text, published_at, seen_at) VALUES (?,?,?,?,?,?,?)",
                           (post, last[1] + 1 if last else 1, digest, title, text, published_at, seen_at)).lastrowid
    return new, "changed" if last else "new"


def save_records(conn, version: int, records: list[dict]) -> int:
    """How many were stored, held ones included: 0 when this version already has its answer, even one without a record."""
    if why := next((p for r in records if (p := schema.problem(r, schema.RECORD, "record"))), None):
        raise ValueError(why)
    post = dict(zip(("title", "text"), conn.execute("SELECT title, text FROM v5_versions WHERE id = ?", (version,)).fetchone()))
    with conn:
        if not conn.execute("INSERT OR IGNORE INTO v5_answers VALUES (?, ?)", (version, schema.VERSION)).rowcount:
            return 0
        conn.executemany("INSERT INTO v5_records (version_id, schema, position, record, held) VALUES (?, ?, ?, ?, ?)",
                         [(version, schema.VERSION, i, json.dumps(r, ensure_ascii=False),
                           json.dumps(why, ensure_ascii=False) if (why := check.gate(r, post)) else None) for i, r in enumerate(records)])
    return len(records)


def records(conn, version: int) -> list[dict]:
    """What another agent may read."""
    return [json.loads(r) for r, in conn.execute(
        "SELECT record FROM v5_records WHERE version_id = ? AND schema = ? AND held IS NULL ORDER BY position", (version, schema.VERSION))]


def held(conn) -> list[tuple[int, dict, list[str]]]:
    """(version id, record, reasons) of everything the gate holds back, for a person."""
    return [(v, json.loads(r), json.loads(why)) for v, r, why in conn.execute(
        "SELECT version_id, record, held FROM v5_records WHERE held IS NOT NULL ORDER BY version_id, position")]


def same_event(a: dict, b: dict) -> str | None:
    """Why two records of different posts are about one event, or None. Careful on purpose: a subject alone never links ("copper
    rose" is written every day), and neither do records that disagree on what happened."""
    if a["category"] != b["category"] or a["status"] != b["status"] or a["metric"] != b["metric"]:
        return None
    if a["movement"] and b["movement"] and a["movement"] != b["movement"]:
        return None
    company = any(score._company(x, y) for x in a["companies"] for y in b["companies"])
    if not company and not any(score.LISTS["commodities"][0](x, y) for x in a["commodities"] for y in b["commodities"]):
        return None
    if a["facility"] and b["facility"] and score._words_agree(a["facility"], b["facility"]):
        return "same subject and facility"
    numbers = sum(any(score._number(x, y) for y in b["numbers"]) for x in a["numbers"])
    return "same subject and numbers" if numbers >= 2 else None


def link(conn) -> int:
    """Relate the records of the latest version of every post, held ones left out; how many links are new. Nothing is merged or removed."""
    rows = [(i, post, date.fromisoformat(day[:10]), json.loads(r)) for i, post, day, r in conn.execute(
        "SELECT r.id, v.post_id, v.published_at, r.record FROM v5_records r JOIN v5_versions v ON v.id = r.version_id WHERE r.schema = ? AND r.held IS NULL "
        "AND v.number = (SELECT max(number) FROM v5_versions WHERE post_id = v.post_id) ORDER BY r.id", (schema.VERSION,))]
    found = [(a[0], b[0], why) for n, a in enumerate(rows) for b in rows[n + 1:]
             if a[1] != b[1] and abs((a[2] - b[2]).days) <= DAYS and (why := same_event(a[3], b[3]))]
    with conn:
        return sum(conn.execute("INSERT OR IGNORE INTO v5_links VALUES (?, ?, ?)", row).rowcount for row in found)
