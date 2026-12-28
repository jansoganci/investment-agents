"""The sender's record of what was acknowledged (`ledger.sql`). A batch is recorded only after the receiver accepted it."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from shared import clock
from shared.radar.changes import record_hash
from shared.radar.export_v2.delta import BATCH_WRITES, Batch, Held

SCHEMA = Path(__file__).with_name("ledger.sql")
TABLE = "radar_enrich_deliveries"


class Ledger:
    def __init__(self, conn):
        """`conn` is a write connection; only this table is written."""
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (TABLE,)).fetchone():
            raise LedgerMissing(f"this database has no {TABLE} table (docs/RADAR_EXPORT_V2.md, Integration)")
        self.conn = conn

    def held(self, target: str) -> dict:
        """(kind, key) → what the receiver last acknowledged."""
        rows = self.conn.execute(f"SELECT kind, key, op, hash, window_day, children FROM {TABLE} WHERE target = ? ORDER BY id",
                                 (target,))
        return {(kind, key): Held(op, digest, day, count) for kind, key, op, digest, day, count in rows}

    def acknowledge(self, target: str, batch: Batch, now: datetime) -> None:
        stamp = clock.utc_iso(now)
        rows = [(target, e.kind, e.key, "remove" if e.record is None else "upsert",
                 None if e.record is None else record_hash(e.record),
                 None if e.record is None else e.record["day"], e.children, e.writes, batch.doc["batch_id"], stamp)
                for e in batch.entries]
        with self.conn:
            self.conn.executemany(
                f"INSERT INTO {TABLE} (target, kind, key, op, hash, window_day, children, writes, batch_id, delivered_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)

    def used_today(self, target: str, now: datetime) -> tuple[int, int]:
        """(expected D1 rows, batches) accepted for `target` in this UTC day, over every epoch of it."""
        since = now.strftime("%Y-%m-%dT00:00:00Z")
        writes, batches = self.conn.execute(
            f"SELECT coalesce(sum(writes), 0), count(DISTINCT batch_id) FROM {TABLE} WHERE target LIKE ? AND delivered_at >= ?",
            (f"{target}:%", since)).fetchone()
        return writes + BATCH_WRITES * batches, batches


class LedgerMissing(Exception):
    pass
