"""What a receiver does not have yet. The difference is between the current view and the last acknowledged delivery
(`radar_deliveries`), by a hash of each record: a corrected or recovered article is sent again, an unchanged one never.

A receiver upserts by id and removes by id, so a batch may safely arrive twice. Batches are applied in the order given."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime

from shared import clock
from shared.radar import contract
from shared.radar.view import View, cfg


class ChangeRefused(Exception):
    """A removal that the passing of time does not explain: most likely the wrong or an empty database."""


@dataclass
class Batch:
    doc: dict                                          # exactly radar.v1
    window_days: dict = field(default_factory=dict)    # (kind, key) → window day, kept with the acknowledgement


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def record_hash(record: dict) -> str:
    return hashlib.sha256(canonical(record)).hexdigest()


def held(conn, target: str) -> dict:
    """(kind, key) → (op, hash, window day) as the receiver last acknowledged it."""
    rows = conn.execute("SELECT kind, key, op, hash, window_day FROM radar_deliveries WHERE target = ? ORDER BY id", (target,))
    return {(kind, key): (op, digest, day) for kind, key, op, digest, day in rows}


def _removals(view: View, have: dict, repair_limit: int | None = None) -> list[tuple[str, str]]:
    removals, unexplained = [], 0
    for (kind, key), (op, _, window_day) in sorted(have.items()):
        current = view.items if kind == "item" else view.days
        if op != "upsert" or key in current:
            continue
        # An article is never deleted locally, so it can only leave the view by growing old. The same holds for a day; the
        # "unknown" day is only a bucket and may empty at any time.
        day = view.item_days.get(key) if kind == "item" else window_day
        if key != contract.UNKNOWN_DAY and (day is None or day >= view.window["from"]):
            if repair_limit is None:
                raise ChangeRefused(f"refused: the receiver holds a {kind} that this database does not explain ({key[:12]}…). "
                                    "Is this the right database?")
            unexplained += 1
            if unexplained > repair_limit:
                continue                     # a repair removes a few at a time; the rest waits for the next one
        removals.append((kind, key))
    return removals


def _chunks(entries: list, size: int, max_bytes: int):
    """At most `size` records and about `max_bytes` of them in one batch. A record larger than that goes alone."""
    part, total = [], 0
    for entry in entries:
        length = len(canonical(entry[2] if entry[2] is not None else entry[1]))
        if part and (len(part) == size or total + length > max_bytes):
            yield part
            part, total = [], 0
        part.append(entry)
        total += length
    if part:
        yield part


def plan(conn, view: View, target: str, now: datetime | None = None, *, have: dict | None = None,
         repair_limit: int | None = None) -> list[Batch]:
    """The batches, in order: items newest first and days, then removals (never mixed with them). Nothing is written.
    A repair passes `have` (what the receiver says it holds) and `repair_limit` (removals that age does not explain)."""
    size, max_bytes = cfg()["batch_size"], cfg()["sync"]["max_batch_bytes"]
    have = held(conn, target) if have is None else have
    changed: list[tuple[str, str, dict | None]] = []
    for kind, records in (("item", view.items), ("day", view.days)):
        for key, record in records.items():
            op, digest, _ = have.get((kind, key), (None, None, None))
            if op != "upsert" or digest != record_hash(record):
                changed.append((kind, key, record))
    removed = [(kind, key, None) for kind, key in _removals(view, have, repair_limit)]

    generated = clock.utc_iso(now)
    batches = []
    for part in [*_chunks(changed, size, max_bytes), *_chunks(removed, size, max_bytes)]:
        items = [r for kind, _, r in part if kind == "item" and r is not None]
        days = [r for kind, _, r in part if kind == "day" and r is not None]
        remove = {"items": [key for kind, key, r in part if kind == "item" and r is None],
                  "days": [key for kind, key, r in part if kind == "day" and r is None]}
        batch_id = hashlib.sha256(canonical([contract.VERSION, items, days, remove])).hexdigest()[:32]
        doc = {"contract": contract.VERSION, "batch_id": batch_id, "generated_at": generated, "window": dict(view.window),
               "items": items, "days": days, "remove": remove}
        contract.check(doc, size)
        batches.append(Batch(doc, {(kind, key): view.record_days[(kind, key)] for kind, key, r in part if r is not None}))
    return batches


def acknowledge(conn, target: str, batch: Batch, now: datetime | None = None) -> None:
    """The receiver took this batch. All of it is recorded in one transaction."""
    stamp, batch_id = clock.utc_iso(now), batch.doc["batch_id"]
    rows = []
    for kind, records, key_field in (("item", batch.doc["items"], "id"), ("day", batch.doc["days"], "day")):
        for record in records:
            key = record[key_field]
            rows.append((target, kind, key, "upsert", record_hash(record), batch.window_days[(kind, key)], batch_id, stamp))
    for kind in ("item", "day"):
        rows += [(target, kind, key, "remove", None, None, batch_id, stamp) for key in batch.doc["remove"][kind + "s"]]
    with conn:
        conn.executemany("INSERT INTO radar_deliveries (target, kind, key, op, hash, window_day, batch_id, delivered_at) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
