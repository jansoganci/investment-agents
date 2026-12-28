"""The `radar.v2` shape (docs/RADAR_EXPORT_V2.md). As `radar.v1`: closed, checked field by field before anything leaves.

No field holds text of a post. Every string is a member of a fixed list, a hex id, a date or time, an entity key, a company
or asset name of at most 100 characters, or a reason code. A quotation, a summary or a body has no place to travel in."""

from __future__ import annotations

import re
from datetime import date

from shared import clock

VERSION = "radar.v2"
SYNC_VERSION = "radar.sync.v2"
SCHEMA_VERSION = 2               # of the cloud tables (meta.enrich_schema_version)

BATCH_FIELDS = ("contract", "batch_id", "generated_at", "window", "events", "analyses", "remove")
WINDOW_FIELDS = ("days", "from", "to")
REMOVE_FIELDS = ("events", "analyses")
REMOVAL_FIELDS = ("id", "reason")
EVENT_FIELDS = ("id", "day", "first_day", "first_article_id", "confidence", "uncertainty", "articles", "related", "entities",
                "claims", "signals", "rules_version", "analyzed_at")
UNCERTAINTY_FIELDS = ("articles", "sources", "counted_signals", "uncounted_signals", "flagged_claims", "truncated")
LINK_FIELDS = ("article_id", "relation", "decided_by")
ENTITY_FIELDS = ("type", "key", "label", "role", "evidence")
CLAIM_FIELDS = ("claim", "article_id", "kind", "attribution", "state", "reading", "effect", "cause", "metric", "change",
                "happened_on", "verdict", "flags")
SIGNAL_FIELDS = ("family", "entity", "metric", "direction", "status", "counted", "basis", "via", "confidence", "claims")
ANALYSIS_FIELDS = ("article_id", "day", "status", "stale", "analyzed_at", "attempted_at", "article_kind", "prompt_version",
                   "schema_version", "counts", "events", "entities", "claims", "signals", "truncated")
COUNT_FIELDS = ("accepted", "flagged", "rejected")
COMMIT_FIELDS = ("contract", "sync_id", "complete", "window", "batches", "records", "health")
HEALTH_FIELDS = ("last_analyzed_at", "analyzed", "waiting_link", "failed", "no_text", "pending", "not_analyzed",
                 "paused_until", "rules_version", "prompt_version", "schema_version")

# Where a signal is shown. A commodity's columns are never added into one direction (DECISIONS.md, 2026-12-28).
PRESSURE_FAMILIES = ("supply_pressure", "demand_pressure", "inventory_pressure")
COUNTED_FAMILIES = ("observed", *PRESSURE_FAMILIES, "reported")
FAMILIES = (*COUNTED_FAMILIES, "forecast", "hypothesis", "unconfirmed")
UNCONFIRMED_STATUSES = ("planned", "allegation", "capacity", "unconfirmed")
STATUSES = ("confirmed", "forecast", "hypothesis", *UNCONFIRMED_STATUSES)
BASES = ("reported", "observed", "rule", "hypothesis")
VIAS = ("supply", "demand", "inventory", "observed")
DIRECTIONS = ("positive", "negative", "neutral", "mixed", "unknown")
CONFIDENCES = ("low", "medium", "high")
RELATIONS = ("first", "development", "same_report", "related")
DECIDERS = ("code", "model", "user")
EVIDENCE = ("quote", "context", "topic", "unchecked")
ENTITY_TYPES = ("company", "commodity", "sector", "region")
ROLES = ("subject", "direct", "supplier", "customer", "competitor", "source_analyst")
CLAIM_KINDS = ("driver", "observation", "figure", "statement")          # opinions are never exported
ATTRIBUTIONS = ("fact", "forecast", "allegation")
STATES = ("happened", "planned", "proposed", "forecast")
READINGS = ("stated", "inferred")
EFFECTS = ("supply_up", "supply_down", "demand_up", "demand_down", "inventory_up", "inventory_down", "input_cost_up",
           "input_cost_down", "selling_price_up", "selling_price_down", "pricing_power_up", "pricing_power_down",
           "capex_up", "capex_down", "none")
CAUSES = ("disruption", "capacity", "regulation_trade", "quota", "weather", "geopolitics", "monetary", "currency",
          "substitution", "technology", "labour", "other")
METRICS = ("price", "supply_volume", "demand_volume", "inventory", "input_cost", "selling_price", "margin", "revenue",
           "capex", "capacity")
CHANGES = ("up", "down", "unchanged", "mixed", "unknown")
VERDICTS = ("accepted", "flagged")
ANALYSIS_STATUSES = ("analyzed", "waiting_link", "failed", "no_text", "pending")
ARTICLE_KINDS = ("driver", "price_only", "corporate", "policy", "forecast_report", "bulletin", "other")
REMOVE_REASONS = ("expired", "retracted")

MAX_KEY, MAX_LABEL = 100, 100
MAX_LINKS, MAX_RELATED, MAX_ENTITIES, MAX_CLAIMS, MAX_SIGNALS, MAX_EVENTS, MAX_FLAGS = 100, 20, 40, 100, 60, 100, 20

ARTICLE_ID = re.compile(r"[0-9a-f]{64}")
EVENT_ID = re.compile(r"ev_[0-9a-f]{20}")
BATCH_ID = re.compile(r"[0-9a-f]{32}")
FLAG = re.compile(r"[a-z][a-z0-9_]{0,39}")
ENTITY_KEY = re.compile(r"(company|commodity|region|sector):[^\x00-\x1f]+")
SIGNAL_ENTITY = re.compile(r"(company|commodity|region|sector|group):[^\x00-\x1f]+")


class ContractError(Exception):
    pass


def _need(cond: bool, what: str) -> None:
    if not cond:
        raise ContractError(f"radar.v2 refused: {what}")


def _record(value, fields: tuple, name: str) -> None:
    _need(isinstance(value, dict) and tuple(value) == fields, f"{name} fields {list(value) if isinstance(value, dict) else value!r}")


def _list(value, limit: int | None, name: str) -> list:
    _need(isinstance(value, list) and (limit is None or len(value) <= limit), name)
    return value


def _one_of(value, allowed: tuple, name: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    _need(isinstance(value, str) and value in allowed, f"{name} {value!r}")


def _match(value, pattern: re.Pattern, name: str, *, limit: int | None = None) -> None:
    _need(isinstance(value, str) and pattern.fullmatch(value) is not None and (limit is None or len(value) <= limit), name)


def _count(value, name: str) -> None:
    _need(type(value) is int and value >= 0, f"{name} must be a count")


def _flag(value, name: str) -> None:
    _need(isinstance(value, bool), f"{name} must be true or false")


def _day(value, name: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    try:
        good = isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        good = False
    _need(good, f"{name} must be a day")


def _time(value, name: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    try:
        good = isinstance(value, str) and clock.utc_iso(clock.parse_utc(value)) == value
    except ValueError:
        good = False
    _need(good, f"{name} must be a UTC time")


def _entity(entity) -> None:
    _record(entity, ENTITY_FIELDS, "entity")
    _one_of(entity["type"], ENTITY_TYPES, "entity type")
    _match(entity["key"], ENTITY_KEY, "entity key", limit=MAX_KEY)
    _need(entity["key"].startswith(entity["type"] + ":"), "entity key and type differ")
    _need(isinstance(entity["label"], str) and 0 < len(entity["label"]) <= MAX_LABEL, "entity label")
    _one_of(entity["role"], ROLES, "role")
    _one_of(entity["evidence"], EVIDENCE, "evidence")


def _claim(claim) -> None:
    _record(claim, CLAIM_FIELDS, "claim")
    _count(claim["claim"], "claim")
    _match(claim["article_id"], ARTICLE_ID, "claim article")
    _one_of(claim["kind"], CLAIM_KINDS, "kind")
    _one_of(claim["attribution"], ATTRIBUTIONS, "attribution")
    _one_of(claim["state"], STATES, "state", optional=True)
    _one_of(claim["reading"], READINGS, "reading", optional=True)
    _one_of(claim["effect"], EFFECTS, "effect", optional=True)
    _one_of(claim["cause"], CAUSES, "cause", optional=True)
    _one_of(claim["metric"], METRICS, "metric", optional=True)
    _one_of(claim["change"], CHANGES, "change", optional=True)
    _day(claim["happened_on"], "happened_on", optional=True)
    _one_of(claim["verdict"], VERDICTS, "verdict")
    for flag in _list(claim["flags"], MAX_FLAGS, "flags"):
        _match(flag, FLAG, "flag")


def _signal(signal) -> None:
    _record(signal, SIGNAL_FIELDS, "signal")
    _one_of(signal["family"], FAMILIES, "family")
    _match(signal["entity"], SIGNAL_ENTITY, "signal entity", limit=MAX_KEY)
    _one_of(signal["metric"], METRICS, "metric")
    _one_of(signal["direction"], DIRECTIONS, "direction")
    _one_of(signal["status"], STATUSES, "status")
    _flag(signal["counted"], "counted")
    _one_of(signal["basis"], BASES, "basis")
    _one_of(signal["via"], VIAS, "via", optional=True)
    _one_of(signal["confidence"], CONFIDENCES, "confidence")
    for ref in _list(signal["claims"], MAX_CLAIMS, "signal claims"):
        _count(ref, "claim reference")
    family, status = signal["family"], signal["status"]
    # a forecast, a hypothesis or an unconfirmed report can never sit in a column of facts
    _need(signal["counted"] == (family in COUNTED_FAMILIES), "counted and family differ")
    _need((family in COUNTED_FAMILIES) == (status == "confirmed"), "family and status differ")
    _need((family == "forecast") == (status == "forecast"), "forecast family and status differ")
    _need((family == "hypothesis") == (status == "hypothesis"), "hypothesis family and status differ")


def subject_of(entity: str) -> str:
    """The entity key a signal stands on: a group's signal (`group:producers:copper`) stands on its commodity."""
    return "commodity:" + "".join(entity.split(":", 2)[2:]) if entity.startswith("group:") else entity


def _common(record: dict) -> None:
    for entity in _list(record["entities"], MAX_ENTITIES, "entities"):
        _entity(entity)
    for claim in _list(record["claims"], MAX_CLAIMS, "claims"):
        _claim(claim)
    refs = {claim["claim"] for claim in record["claims"]}
    _need(len(refs) == len(record["claims"]), "a claim is listed twice")
    keys = {entity["key"] for entity in record["entities"]}
    for signal in _list(record["signals"], MAX_SIGNALS, "signals"):
        _signal(signal)
        _need(bool(signal["claims"]) and set(signal["claims"]) <= refs, "a signal points at a claim the record does not hold")
        _need(subject_of(signal["entity"]) in keys, "a signal stands on an entity the record does not hold")


def check_event(event: dict) -> None:
    _record(event, EVENT_FIELDS, "event")
    _match(event["id"], EVENT_ID, "event id")
    _day(event["day"], "day")
    _day(event["first_day"], "first_day")
    _need(event["first_day"] <= event["day"], "first_day is after day")
    if event["first_article_id"] is not None:
        _match(event["first_article_id"], ARTICLE_ID, "first_article_id")
    _one_of(event["confidence"], CONFIDENCES, "confidence")
    doubt = event["uncertainty"]
    _record(doubt, UNCERTAINTY_FIELDS, "uncertainty")
    for name in UNCERTAINTY_FIELDS[:-1]:
        _count(doubt[name], name)
    _flag(doubt["truncated"], "truncated")
    for link in _list(event["articles"], MAX_LINKS, "articles"):
        _record(link, LINK_FIELDS, "link")
        _match(link["article_id"], ARTICLE_ID, "linked article")
        _one_of(link["relation"], RELATIONS, "relation")
        _one_of(link["decided_by"], DECIDERS, "decided_by")
    _need(len({link["article_id"] for link in event["articles"]}) == len(event["articles"]), "an article is linked twice")
    for other in _list(event["related"], MAX_RELATED, "related"):
        _match(other, EVENT_ID, "related event")
    _common(event)
    listed = {link["article_id"] for link in event["articles"]}
    _need(all(claim["article_id"] in listed for claim in event["claims"]), "a claim's article is not listed")
    counted = sum(signal["counted"] for signal in event["signals"])
    _need((doubt["counted_signals"], doubt["uncounted_signals"]) == (counted, len(event["signals"]) - counted),
          "signal counts differ from the signals")
    _need(doubt["flagged_claims"] == sum(claim["verdict"] == "flagged" for claim in event["claims"]),
          "flagged_claims differs from the claims")
    _count(event["rules_version"], "rules_version")
    _time(event["analyzed_at"], "analyzed_at", optional=True)


def check_analysis(record: dict) -> None:
    _record(record, ANALYSIS_FIELDS, "analysis")
    _match(record["article_id"], ARTICLE_ID, "article id")
    _day(record["day"], "day")
    _one_of(record["status"], ANALYSIS_STATUSES, "status")
    _flag(record["stale"], "stale")
    _time(record["analyzed_at"], "analyzed_at", optional=True)
    _time(record["attempted_at"], "attempted_at", optional=True)
    _one_of(record["article_kind"], ARTICLE_KINDS, "article_kind", optional=True)
    for name in ("prompt_version", "schema_version"):
        if record[name] is not None:
            _count(record[name], name)
    _record(record["counts"], COUNT_FIELDS, "counts")
    for name in COUNT_FIELDS:
        _count(record["counts"][name], name)
    for event in _list(record["events"], MAX_EVENTS, "events"):
        _match(event, EVENT_ID, "event id")
    _common(record)
    _need(all(claim["article_id"] == record["article_id"] for claim in record["claims"]), "a claim of another article")
    _flag(record["truncated"], "truncated")


def _window(window) -> None:
    _record(window, WINDOW_FIELDS, "window")
    _need(type(window["days"]) is int and window["days"] >= 1, "window days")
    _day(window["from"], "window from")
    _day(window["to"], "window to")
    _need(window["from"] <= window["to"], "window")


def record_count(batch: dict) -> int:
    return (len(batch["events"]) + len(batch["analyses"])
            + len(batch["remove"]["events"]) + len(batch["remove"]["analyses"]))


def check(batch: dict, max_records: int) -> None:
    """Raises ContractError when the batch is not exactly radar.v2."""
    _record(batch, BATCH_FIELDS, "batch")
    _need(batch["contract"] == VERSION, f"contract {batch['contract']!r}")
    _match(batch["batch_id"], BATCH_ID, "batch_id")
    _time(batch["generated_at"], "generated_at")
    _window(batch["window"])
    for event in _list(batch["events"], None, "events"):
        check_event(event)
    for record in _list(batch["analyses"], None, "analyses"):
        check_analysis(record)
    _record(batch["remove"], REMOVE_FIELDS, "remove")
    for kind, pattern in (("events", EVENT_ID), ("analyses", ARTICLE_ID)):
        for removal in _list(batch["remove"][kind], None, f"remove.{kind}"):
            _record(removal, REMOVAL_FIELDS, "removal")
            _match(removal["id"], pattern, "removed id")
            _one_of(removal["reason"], REMOVE_REASONS, "reason")
    records = record_count(batch)
    _need(0 < records <= max_records, f"{records} records in one batch (1–{max_records})")


def check_commit(commit: dict) -> None:
    """Raises ContractError when the closing message of a sync is not exactly radar.sync.v2."""
    _record(commit, COMMIT_FIELDS, "commit")
    _need(commit["contract"] == SYNC_VERSION, "contract")
    _time(commit["sync_id"], "sync_id")
    _flag(commit["complete"], "complete")
    _window(commit["window"])
    _count(commit["batches"], "batches")
    _count(commit["records"], "records")
    health = commit["health"]
    _record(health, HEALTH_FIELDS, "health")
    _time(health["last_analyzed_at"], "last_analyzed_at", optional=True)
    _time(health["paused_until"], "paused_until", optional=True)
    for name in ("analyzed", "waiting_link", "failed", "no_text", "pending", "not_analyzed", "rules_version"):
        _count(health[name], name)
    for name in ("prompt_version", "schema_version"):
        if health[name] is not None:
            _count(health[name], name)
