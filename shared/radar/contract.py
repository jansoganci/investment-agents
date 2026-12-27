"""The radar.v1 shape (docs/RADAR_CONTRACT.md). Writing is checked field by field: a batch with a field too many, a field too
few or a wrong value is refused before it leaves this program."""

from __future__ import annotations

import re
from datetime import date

from shared import clock

VERSION = "radar.v1"
SYNC_VERSION = "radar.sync.v1"        # the commit message that closes a sync (docs/RADAR_SYNC.md)

BATCH_FIELDS = ("contract", "batch_id", "generated_at", "window", "items", "days", "remove")
WINDOW_FIELDS = ("days", "from", "to")
REMOVE_FIELDS = ("items", "days")
ITEM_FIELDS = ("id", "source", "url", "title", "published_at", "first_seen_at", "day", "text_status", "summary_status",
               "summary_en", "summary_tr", "tags", "entities")
ENTITY_FIELDS = ("type", "key", "label", "us_listed")
DAY_FIELDS = ("day", "items", "by_source", "by_entity", "scans")
SOURCE_COUNT_FIELDS = ("source", "items")
ENTITY_COUNT_FIELDS = ("type", "key", "us_listed", "items")
SCAN_COUNT_FIELDS = ("source", "outcome", "count")
COMMIT_FIELDS = ("contract", "sync_id", "complete", "window", "batches", "records", "health")
HEALTH_FIELDS = ("sources", "pending_translations")
HEALTH_SOURCE_FIELDS = ("source", "last_scan_at", "outcome")

# `theme` and `macro` are reserved for later analysis: a reader accepts them, nothing writes them yet.
ENTITY_TYPES = ("company", "commodity", "sector", "region", "theme", "macro")
TEXT_STATUSES = ("full", "cut")
SUMMARY_STATUSES = ("ready", "pending", "failed", "none")
SCAN_OUTCOMES = ("not_attempted", "running", "complete", "partial", "failed")
UNKNOWN_DAY = "unknown"

MAX_TITLE, MAX_SUMMARY, MAX_NAME, MAX_TAGS, MAX_ENTITIES, MAX_URL = 500, 600, 100, 30, 40, 1000
MAX_SOURCES = 20

ID = re.compile(r"[0-9a-f]{64}")
BATCH_ID = re.compile(r"[0-9a-f]{32}")
# scheme, host and path only: no user name, no query, no fragment
URL = re.compile(r"https?://[^/\s?#@]+(/[^\s?#]*)?")


class ContractError(Exception):
    pass


def _need(cond: bool, what: str) -> None:
    if not cond:
        raise ContractError(f"radar.v1 refused: {what}")


def _record(value, fields: tuple, name: str) -> None:
    _need(isinstance(value, dict) and tuple(value) == fields, f"{name} fields {list(value) if isinstance(value, dict) else value!r}")


def _text(value, limit: int, name: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    _need(isinstance(value, str) and 0 < len(value) <= limit, f"{name} must be 1–{limit} characters")


def _count(value, name: str) -> None:
    _need(type(value) is int and value >= 0, f"{name} must be a count")


def _list(value, name: str) -> list:
    _need(isinstance(value, list), f"{name} must be a list")
    return value


def _day(value) -> bool:
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _time(value) -> bool:
    try:
        return isinstance(value, str) and clock.utc_iso(clock.parse_utc(value)) == value
    except ValueError:
        return False


def check_item(item: dict) -> None:
    _record(item, ITEM_FIELDS, "item")
    _need(isinstance(item["id"], str) and ID.fullmatch(item["id"]) is not None, "item id")
    _text(item["source"], MAX_NAME, "source")
    _text(item["url"], MAX_URL, "url")
    _need(URL.fullmatch(item["url"]) is not None, "url must be a plain web address")
    _text(item["title"], MAX_TITLE, "title", optional=True)
    _need(item["published_at"] is None or _time(item["published_at"]), "published_at")
    _need(_time(item["first_seen_at"]), "first_seen_at")
    _need(item["day"] is None or _day(item["day"]), "day")
    _need((item["day"] is None) == (item["published_at"] is None), "day without a publication time, or the other way round")
    _need(item["text_status"] in TEXT_STATUSES, f"text_status {item['text_status']!r}")
    status = item["summary_status"]
    _need(status in SUMMARY_STATUSES, f"summary_status {status!r}")
    _text(item["summary_en"], MAX_SUMMARY, "summary_en", optional=True)
    _text(item["summary_tr"], MAX_SUMMARY, "summary_tr", optional=True)
    _need((item["summary_en"] is None) == (status == "none"), "summary_en does not match summary_status")
    _need((item["summary_tr"] is not None) == (status == "ready"), "summary_tr does not match summary_status")
    tags = item["tags"]
    _need(isinstance(tags, list) and len(tags) <= MAX_TAGS, "tags")
    for tag in tags:
        _text(tag, MAX_NAME, "tag")
    entities = item["entities"]
    _need(isinstance(entities, list) and len(entities) <= MAX_ENTITIES, "entities")
    for entity in entities:
        _record(entity, ENTITY_FIELDS, "entity")
        _need(entity["type"] in ENTITY_TYPES, f"entity type {entity['type']!r}")
        _text(entity["key"], MAX_NAME, "entity key")
        _text(entity["label"], MAX_NAME, "entity label")
        us = entity["us_listed"]
        _need(us is None or (entity["type"] == "company" and isinstance(us, bool)), "us_listed")
    _need(len({(e["type"], e["key"], e["us_listed"]) for e in entities}) == len(entities), "an entity is listed twice")


def check_day(record: dict) -> None:
    _record(record, DAY_FIELDS, "day")
    _need(record["day"] == UNKNOWN_DAY or _day(record["day"]), f"day {record['day']!r}")
    _count(record["items"], "items")
    for row in _list(record["by_source"], "by_source"):
        _record(row, SOURCE_COUNT_FIELDS, "by_source")
        _text(row["source"], MAX_NAME, "source")
        _count(row["items"], "items")
    for row in _list(record["by_entity"], "by_entity"):
        _record(row, ENTITY_COUNT_FIELDS, "by_entity")
        _need(row["type"] in ENTITY_TYPES, "entity type")
        _text(row["key"], MAX_NAME, "entity key")
        _need(row["us_listed"] is None or isinstance(row["us_listed"], bool), "us_listed")
        _count(row["items"], "items")
    for row in _list(record["scans"], "scans"):
        _record(row, SCAN_COUNT_FIELDS, "scans")
        _text(row["source"], MAX_NAME, "source")
        _need(row["outcome"] in SCAN_OUTCOMES, f"scan outcome {row['outcome']!r}")
        _count(row["count"], "count")


def _window(window) -> None:
    _record(window, WINDOW_FIELDS, "window")
    _need(type(window["days"]) is int and window["days"] >= 1 and _day(window["from"]) and _day(window["to"])
          and window["from"] <= window["to"], "window")


def check_commit(commit: dict) -> None:
    """Raises ContractError when the closing message of a sync is not exactly radar.sync.v1."""
    _record(commit, COMMIT_FIELDS, "commit")
    _need(commit["contract"] == SYNC_VERSION, "contract")
    _need(_time(commit["sync_id"]), "sync_id")
    _need(isinstance(commit["complete"], bool), "complete")
    _window(commit["window"])
    _count(commit["batches"], "batches")
    _count(commit["records"], "records")
    _record(commit["health"], HEALTH_FIELDS, "health")
    _need(len(_list(commit["health"]["sources"], "sources")) <= MAX_SOURCES, "sources")
    for row in commit["health"]["sources"]:
        _record(row, HEALTH_SOURCE_FIELDS, "source")
        _text(row["source"], MAX_NAME, "source")
        _need(row["last_scan_at"] is None or _time(row["last_scan_at"]), "last_scan_at")
        _need(row["outcome"] in SCAN_OUTCOMES, "outcome")
    _count(commit["health"]["pending_translations"], "pending_translations")


def check(batch: dict, max_records: int) -> None:
    """Raises ContractError when the batch is not exactly radar.v1."""
    _record(batch, BATCH_FIELDS, "batch")
    _need(batch["contract"] == VERSION, f"contract {batch['contract']!r}")
    _need(isinstance(batch["batch_id"], str) and BATCH_ID.fullmatch(batch["batch_id"]) is not None, "batch_id")
    _need(_time(batch["generated_at"]), "generated_at")
    _window(batch["window"])
    for item in _list(batch["items"], "items"):
        check_item(item)
    for record in _list(batch["days"], "days"):
        check_day(record)
    _record(batch["remove"], REMOVE_FIELDS, "remove")
    for key in _list(batch["remove"]["items"], "remove.items"):
        _need(isinstance(key, str) and ID.fullmatch(key) is not None, "removed item id")
    for key in _list(batch["remove"]["days"], "remove.days"):
        _need(key == UNKNOWN_DAY or _day(key), "removed day")
    records = len(batch["items"]) + len(batch["days"]) + len(batch["remove"]["items"]) + len(batch["remove"]["days"])
    _need(0 < records <= max_records, f"{records} records in one batch (1–{max_records})")
