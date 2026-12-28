"""What a receiver does not have yet, what it must drop, and what each batch is expected to cost in D1 rows.

A removal says why:
    expired      the record left the rolling window
    retracted    the database corrected itself (a claim re-read, a link removed, a newer answer without it)
A record this database has never known is neither: it means the wrong or an older database, and nothing is sent."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime

from shared import clock
from shared.radar.changes import canonical, record_hash
from shared.radar.export_v2 import contract
from shared.radar.export_v2.project import Projection

# D1 rows, index entries included, as the receiver charges them (cloud/radar-ingest/src/enrichment/store.js)
PARENT = {"event": 2, "analysis": 1}
CHILD = 2                        # one index row of a record, with its own index
BATCH_WRITES = 4
KINDS = (("event", "events"), ("analysis", "analyses"))


class ChangeRefused(Exception):
    pass


@dataclass(frozen=True)
class Held:
    op: str
    hash: str | None
    window_day: str | None
    children: int


@dataclass
class Entry:
    kind: str
    key: str
    record: dict | None          # None = remove
    reason: str | None
    children: int
    writes: int


@dataclass
class Batch:
    doc: dict
    entries: list = field(default_factory=list)

    @property
    def writes(self) -> int:
        return BATCH_WRITES + sum(e.writes for e in self.entries)


def children(kind: str, record: dict) -> int:
    """The index rows the receiver writes for one record."""
    signals = len(record["signals"])
    if kind == "analysis":
        return signals
    return len(record["articles"]) + len({(e["type"], e["key"]) for e in record["entities"]}) + signals


def _removals(projection: Projection, have: dict, repair_limit: int | None) -> list[Entry]:
    out, unknown = [], 0
    current = {"event": projection.events, "analysis": projection.analyses}
    for (kind, key), held in sorted(have.items()):
        if held.op != "upsert" or key in current[kind]:
            continue
        if (kind, key) in projection.known:
            day = projection.known[(kind, key)]
            reason = "expired" if day is None or day < projection.window["from"] else "retracted"
        else:
            if repair_limit is None:
                raise ChangeRefused(f"refused: the receiver holds an {kind} that this database never had ({key[:12]}…). "
                                    "Is this the right database?")
            unknown += 1
            if unknown > repair_limit:
                continue
            expired = held.window_day is not None and held.window_day < projection.window["from"]
            reason = "expired" if expired else "retracted"
        out.append(Entry(kind, key, None, reason, 0, PARENT[kind] + CHILD * held.children))
    return out


def _chunks(entries: list, size: int, max_bytes: int):
    part, total = [], 0
    for entry in entries:
        length = len(canonical(entry.record if entry.record is not None else entry.key))
        if part and (len(part) == size or total + length > max_bytes):
            yield part
            part, total = [], 0
        part.append(entry)
        total += length
    if part:
        yield part


def plan(projection: Projection, have: dict, now: datetime, *, batch_size: int, max_bytes: int,
         repair_limit: int | None = None) -> list[Batch]:
    """The batches in the order they matter when a day's limit is short: what the database took back, then what is new or
    changed (newest day first; in a day the cheap analyses before the events, so that they are never crowded out), then what
    only grew old. Removals never share a batch with records. `have` is (kind, key) → Held. Nothing is written."""
    changed = []
    for kind, records in (("event", projection.events), ("analysis", projection.analyses)):
        for key, record in records.items():
            held = have.get((kind, key))
            if held and held.op == "upsert" and held.hash == record_hash(record):
                continue
            own = children(kind, record)
            old = held.children if held and held.op == "upsert" else 0
            changed.append(Entry(kind, key, record, None, own, PARENT[kind] + CHILD * (own + old)))
    changed.sort(key=lambda e: (e.record["day"], e.kind == "analysis", e.key), reverse=True)
    removals = _removals(projection, have, repair_limit)

    generated = clock.utc_iso(now)
    batches = []
    for part in [*_chunks([e for e in removals if e.reason == "retracted"], batch_size, max_bytes),
                 *_chunks(changed, batch_size, max_bytes),
                 *_chunks([e for e in removals if e.reason == "expired"], batch_size, max_bytes)]:
        content = {name: [e.record for e in part if e.kind == kind and e.record is not None] for kind, name in KINDS}
        remove = {name: [{"id": e.key, "reason": e.reason} for e in part if e.kind == kind and e.record is None]
                  for kind, name in KINDS}
        batch_id = hashlib.sha256(canonical([contract.VERSION, content["events"], content["analyses"], remove])).hexdigest()[:32]
        doc = {"contract": contract.VERSION, "batch_id": batch_id, "generated_at": generated,
               "window": dict(projection.window), "events": content["events"], "analyses": content["analyses"],
               "remove": remove}
        contract.check(doc, batch_size)
        batches.append(Batch(doc, part))
    return batches
