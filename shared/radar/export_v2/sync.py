"""Sends what the cloud copy lacks of `radar.v2`, after the news itself (`shared/radar/sync.py`). Same receiver, same service
token, same database identity; its own routes, tables, watermark, delivery record and daily share of writes. Off unless
`radar.enrich_sync.enabled` is true (docs/RADAR_EXPORT_V2.md).

Nothing is sent unless the cloud says its newest `radar.v1` sync is complete. A batch is recorded as delivered only after the
receiver accepted it, so whatever fails is sent again. A sync is closed with a commit."""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from shared import clock, config
from shared.radar import sync as radar_sync
from shared.radar import view
from shared.radar.export_v2 import contract, delta, project, source
from shared.radar.export_v2.ledger import Ledger
from shared.radar.lock import single_run

JOB = "radar-enrich-sync"
LOCK_FILE = "radar-enrich-sync.lock"
PATH = "/v2/enrichment"
# `radar.enrich_sync` in settings.yaml. `enabled` switches radar.v2 on at all, `after_sync` lets an ordinary radar.v1 sync
# continue with it; both are off unless set. The write limit covers new records and, after 90 days, the removal of the old
# ones; the receiver's 25,000 rows a day, shared with the news, stay the ceiling of both together.
DEFAULTS = {"enabled": False, "after_sync": False, "batch_size": 5, "max_batch_bytes": 200_000, "daily_write_limit": 12_000,
            "daily_request_limit": 400}
QUOTAS = ("write_budget", "d1_quota")
NEWS_FIRST = "radar.v2 waits: the cloud's newest radar.v1 sync is not complete."


def settings() -> dict:
    return {**DEFAULTS, **((config.settings().get("radar") or {}).get("enrich_sync") or {})}


@dataclass
class Report:
    sent: int = 0
    waiting: int = 0
    complete: bool = False
    notes: list = field(default_factory=list)


def projection(now: datetime, rules=None) -> project.Projection:
    return project.build(source.snapshot(now), view.cfg()["window_days"], now, rules)


def _state(conn, transport) -> dict:
    """The receiver as it is, after checking that it has these routes, speaks our versions and belongs to this database."""
    try:
        state = transport("GET", f"{PATH}/state")
    except radar_sync.Refused as exc:
        if exc.code == "not_found":
            raise radar_sync.SyncError("the receiver has no radar.v2 routes; nothing was sent") from None
        raise
    if (state.get("sync_contract"), state.get("batch_contract"), state.get("schema_version")) != (
            contract.SYNC_VERSION, contract.VERSION, contract.SCHEMA_VERSION):
        raise radar_sync.SyncError("the receiver speaks another version; nothing was sent")
    mine = radar_sync.source_id(conn)
    if not state.get("source_id") or mine is None:
        raise radar_sync.SyncError("the cloud copy is not initialised. Run the radar.v1 sync --init once.")
    if state["source_id"] != mine:
        raise radar_sync.SyncError("the cloud copy belongs to another database; nothing was sent")
    if not re.fullmatch(r"[0-9a-f]{16}", str(state.get("epoch"))):
        raise radar_sync.SyncError("the receiver's answer is not understood; nothing was sent")
    return state


def _news_complete(transport) -> bool:
    """The newest radar.v1 sync the receiver has seen was committed as complete. An interrupted one, one cut short by a limit
    and a first fill that is still under way are not."""
    state = transport("GET", "/v1/state")
    done = (state.get("last_complete") or {}).get("sync_id")
    return bool(done) and done == state.get("watermark")


def _later(state: dict, now: datetime) -> datetime:
    last = state.get("watermark")
    return max(now, clock.parse_utc(last) + timedelta(seconds=1)) if last else now


def _send(ledger: Ledger, transport, key: str, target: str, batches: list, now: datetime, state: dict, report: Report,
          headers: dict) -> int:
    limits = settings()
    writes, requests = ledger.used_today(target, now)
    total = sum(len(b.entries) for b in batches)
    sent, full = 0, False
    for batch in batches:
        only_removals = not (batch.doc["events"] or batch.doc["analyses"])
        if full and not only_removals:
            continue
        if writes + batch.writes > limits["daily_write_limit"] or requests + 1 > limits["daily_request_limit"]:
            report.notes.append("Today's sending limit is reached; the rest goes tomorrow.")
            break
        try:
            answer = transport("POST", f"{PATH}/batches", batch.doc, headers)
        except radar_sync.Refused as exc:
            if exc.code in QUOTAS:
                report.notes.append("The cloud's daily write limit is reached; the rest goes tomorrow.")
                break
            if exc.code == "retraction_limit":
                report.notes.append("The cloud takes only part of today's corrections; the rest goes tomorrow.")
                continue
            if exc.code == "storage_full":
                report.notes.append("The cloud database is full: only removals are sent.")
                full = True
                continue
            raise
        if answer.get("batch_id") != batch.doc["batch_id"]:
            raise radar_sync.Unreachable("the receiver did not confirm the batch")
        ledger.acknowledge(key, batch, now)
        writes, requests, sent = writes + batch.writes, requests + 1, sent + 1
        report.sent += len(batch.entries)
    report.waiting = total - report.sent
    return sent


def _run(conn, transport, target: str, now: datetime | None, rules, *, repair: bool) -> Report:
    report = Report()
    ledger = Ledger(conn)
    now = now or clock.now_utc()
    with single_run(LOCK_FILE) as ours:
        if not ours:
            report.notes.append("Another enrichment sync is running; this one leaves.")
            return report
        state = _state(conn, transport)
        if state.get("paused"):
            report.notes.append("The receiver is paused; nothing was sent.")
            return report
        if not _news_complete(transport):
            report.notes.append(NEWS_FIRST)
            return report
        now = _later(state, now)
        current = projection(now, rules)
        key = f"{target}:{state['epoch']}"
        limits = settings()
        have, repair_limit = ledger.held(key), None
        if repair:
            have = cloud_records(transport)
            repair_limit = max(1, len(have) // 20)
        batches = delta.plan(current, have, now, batch_size=limits["batch_size"], max_bytes=limits["max_batch_bytes"],
                             repair_limit=repair_limit)
        headers = {"X-Radar-Source": state["source_id"]}
        sent = _send(ledger, transport, key, target, batches, now, state, report, headers)
        doc = {"contract": contract.SYNC_VERSION, "sync_id": clock.utc_iso(now), "complete": report.waiting == 0,
               "window": dict(current.window), "batches": sent, "records": report.sent, "health": current.health}
        contract.check_commit(doc)
        transport("POST", f"{PATH}/commit", doc, headers)
        report.complete = doc["complete"]
    return report


def sync(conn, transport, target: str, now: datetime | None = None, *, rules=None) -> Report:
    """One ordinary sync. `conn` is a write connection, used for the delivery record only."""
    return _run(conn, transport, target, now, rules, repair=False)


def repair(conn, transport, target: str, now: datetime | None = None, *, rules=None) -> Report:
    """Make the cloud copy match this database, from what the cloud says it holds. By hand only."""
    return _run(conn, transport, target, now, rules, repair=True)


def cloud_records(transport) -> dict:
    """(kind, key) → delta.Held for everything the receiver says it holds."""
    found = {}
    for kind, plural in delta.KINDS:
        after = ""
        while True:
            page = transport("GET", f"{PATH}/manifest?kind={plural}&after={urllib.parse.quote(after)}")
            for key, digest, window_day, count in page["rows"]:
                found[(kind, key)] = delta.Held("upsert", digest, window_day, count)
            if not page.get("next"):
                break
            if page["next"] <= after:
                raise radar_sync.SyncError("the receiver's list does not end")
            after = page["next"]
    return found


def verify(conn, transport, target: str) -> radar_sync.Difference:
    """Compare the cloud copy with what this database recorded as delivered. Changes nothing."""
    state = _state(conn, transport)
    held = Ledger(conn).held(f"{target}:{state['epoch']}")
    mine = {k: v for k, v in held.items() if v.op == "upsert"}
    cloud = cloud_records(transport)
    return radar_sync.Difference(missing=len(mine.keys() - cloud.keys()),
                                 different=sum(mine[k].hash != cloud[k].hash for k in mine.keys() & cloud.keys()),
                                 extra=len(cloud.keys() - mine.keys()))
