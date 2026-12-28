"""The adapter from the engine's tables (database steps 23 and 24, and the v3 columns when they exist) to `model.Snapshot`.

Reading is enforced by an SQLite authorizer: an article's text and title, every quotation column (`quote`, `value_text`,
`cause_quote`, `period_text`), the stored model answer and every portfolio table are refused by SQLite itself. One fixed
query is the exception (`_seen_price_wording`): the passage of a price observation goes to the wording check inside SQLite
and only reason codes come back. The mention and context words inside a claim's `subjects` JSON are read into memory and go
no further: the contract has no field for them. Read only; nothing is written."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import datetime

from shared import clock
from shared import db as dbmod
from shared.radar import view, wording
from shared.radar.export_v2.model import Article, Attempt, Link, Snapshot

READS = {
    "sqlite_master": {"name", "type"},
    "articles": {"id", "url", "site", "published_at", "created_at"},
    "radar_enrichments": {"id", "article_id", "input_hash", "prompt_version", "schema_version", "status", "article_kind",
                          "created_at"},
    "radar_claims": {"id", "enrichment_id", "article_id", "kind", "attribution", "state", "effect", "cause", "metric",
                     "change", "happened_on", "verdict", "reasons", "subjects", "source_name", "source_class",
                     "anchor", "development", "reading",        # anchor, source_name and product: only "is there one"
                     "product", "product_relation", "market", "compared_to"},   # impact rules and scope flags only
    "radar_events": {"event_id", "first_article_id"},
    "radar_event_claims": {"id", "event_id", "claim_id", "relation", "decided_by"},
    "radar_ai_pauses": {"resume_at"},
    "radar_queue": {"article_id"},
    "radar_mappings": {"id", "kind", "name", "decision", "target_key"},
}
NEEDED = ("radar_enrichments", "radar_claims", "radar_events", "radar_event_claims")

# What the wording check of a price observation reads. The passage is only ever an argument of `seen_wording`.
WORDING_READS = {"radar_claims": {"", "id", "kind", "metric", "attribution", "change", "subjects", "quote"}}
WORDING_QUERY = ("SELECT id, seen_wording(quote, kind, metric, attribution, change, subjects) FROM radar_claims "
                 "WHERE kind = 'observation' AND metric = 'price'")


class SourceError(Exception):
    pass


def _authorizer(action, arg1, arg2, *_):
    if action == sqlite3.SQLITE_READ:
        # an empty column name: SQLite asks about a table as a whole (count(*)); only the listed tables
        allowed = arg1 in READS and (not arg2 or arg2 in READS[arg1])
        return sqlite3.SQLITE_OK if allowed else sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_TRANSACTION):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect() -> tuple[sqlite3.Connection, set, set]:
    """(a connection that reads the listed columns and nothing else, the tables there are, the columns of radar_claims)."""
    conn = dbmod.connect_readonly()
    tables = {name for name, in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    columns = {row[1] for row in conn.execute("PRAGMA table_info(radar_claims)")}
    missing = [name for name in NEEDED if name not in tables]
    if missing:
        conn.close()
        raise SourceError(f"this database has no enrichment tables ({', '.join(missing)}); nothing to export")
    conn.set_authorizer(_authorizer)
    return conn, tables, columns


def _json(text: str | None) -> list:
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def _wording_authorizer(action, arg1, arg2, *_):
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_OK if (arg2 or "") in WORDING_READS.get(arg1, ()) else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION) else sqlite3.SQLITE_DENY


def _codes(quote, kind, metric, attribution, change, subjects) -> str:
    return ",".join(wording.observed_wording({
        "quote": quote, "kind": kind, "metric": metric, "attribution": attribution, "change": change,
        "subjects": [s for s in _json(subjects) if isinstance(s, dict)]}))


def _seen_price_wording(conn) -> dict[int, list[str]]:
    """claim id → the wording reasons of its passage, for claims stored before the check reached observations: without
    them this export would call a move confirmed that the report and the digest, which have the passage, call a forecast.
    The strict authorizer is back before this returns, and changing it expires every prepared statement."""
    conn.create_function("seen_wording", 6, _codes)
    conn.set_authorizer(_wording_authorizer)
    try:
        return {number: codes.split(",") for number, codes in conn.execute(WORDING_QUERY) if codes}
    finally:
        conn.set_authorizer(_authorizer)


def _mapper(conn, tables: set):
    """My decisions about entity names, as the engine applies them, when this checkout has them (extract.v3)."""
    if "radar_mappings" not in tables or importlib.util.find_spec("shared.radar.mappings") is None:
        return lambda subjects: subjects
    from shared.radar import mappings

    decided = mappings.decisions(conn)
    return lambda subjects: mappings.apply(subjects, decided)


def snapshot(now: datetime | None = None) -> Snapshot:
    conn, tables, columns = connect()
    try:
        conn.execute("BEGIN")                                   # one consistent state, while the engine may be writing
        return _read(conn, tables, columns, now or clock.now_utc())
    finally:
        conn.close()


def _read(conn, tables: set, columns: set, now: datetime) -> Snapshot:
    articles = {number: Article(view.item_id(url), view.window_day(published, created), site or "unknown")
                for number, url, site, published, created in conn.execute(
                    "SELECT id, url, site, published_at, created_at FROM articles")}

    attempts: dict = {}
    for number, status, digest, prompt, schema, created, kind in conn.execute(
            "SELECT article_id, status, input_hash, prompt_version, schema_version, created_at, article_kind "
            "FROM radar_enrichments ORDER BY id"):
        attempts.setdefault(number, []).append(Attempt(status, digest, prompt, schema, created, kind))

    subjects_of = _mapper(conn, tables)
    seen = _seen_price_wording(conn)
    extra = ", ".join(f"c.{name}" if name in columns else f"NULL AS {name}"
                      for name in ("development", "reading", "product_relation", "market", "compared_to"))
    extra += ", " + ("coalesce(c.product, '') != ''" if "product" in columns else "0") + " AS product"
    cursor = conn.execute(
        "SELECT c.id, c.article_id AS article, c.kind, c.attribution, c.state, c.effect, c.cause, c.metric, c.change, "
        "c.happened_on, c.verdict, c.reasons, c.subjects, coalesce(c.source_name, '') != '' AS source_name, c.source_class, "
        "c.kind = 'statement' AND coalesce(c.effect, 'none') = 'none' AND trim(coalesce(c.anchor, '')) = '' AS bare, "
        f"e.article_kind, {extra} FROM radar_claims c JOIN radar_enrichments e ON e.id = c.enrichment_id "
        "WHERE c.enrichment_id = (SELECT max(n.id) FROM radar_enrichments n WHERE n.article_id = c.article_id "
        "AND n.status = 'ok') ORDER BY c.id")
    names = [d[0] for d in cursor.description]
    claims = []
    for row in cursor:
        claim = dict(zip(names, row))
        claim["reasons"] = _json(claim["reasons"])
        claim["reasons"] += [r for r in seen.get(claim["id"], ()) if r not in claim["reasons"]]
        claim["subjects"] = subjects_of([s for s in _json(claim["subjects"]) if isinstance(s, dict)])
        claim["source_name"] = bool(claim["source_name"])
        claim["bare"] = bool(claim["bare"])
        claim["product"] = "narrower product" if claim["product"] else None
        claims.append(claim)

    links = [Link(*row) for row in conn.execute(
        "SELECT event_id, claim_id, relation, decided_by FROM radar_event_claims ORDER BY id")]
    events = dict(conn.execute("SELECT event_id, first_article_id FROM radar_events"))
    event_articles: dict = {}
    for event, number in conn.execute("SELECT m.event_id, c.article_id FROM radar_event_claims m "
                                      "JOIN radar_claims c ON c.id = m.claim_id WHERE m.relation != 'related'"):
        event_articles.setdefault(event, set()).add(number)

    queued, paused = set(), None
    if "radar_queue" in tables:
        queued = {number for number, in conn.execute("SELECT article_id FROM radar_queue")}
    if "radar_ai_pauses" in tables:
        later = [at for at, in conn.execute("SELECT resume_at FROM radar_ai_pauses") if clock.parse_utc(at) > now]
        paused = clock.utc_iso(max(map(clock.parse_utc, later))) if later else None
    return Snapshot(articles, attempts, claims, links, events, event_articles, queued, paused)
