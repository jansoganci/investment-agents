"""Every job writes one `runs` row: start, end, `ok` / `error`, dollars (roadmap section 3, "Rules that prevent spending").

    with runlog.run("prices") as r:
        r.add_cost(0.01)

The row is written as `running` at the start (so `/status` sees it) and closed at the end.
"""

from __future__ import annotations

import sys
import traceback
from contextlib import contextmanager
from datetime import timedelta
from typing import Callable

from shared import clock, notify, source_archive
from shared import db as dbmod


ABANDONED_AFTER = timedelta(hours=3)   # longer than any job (the Hermes script timeout is 2 h): a `running` row this old belongs to a dead process


class Run:
    def __init__(self, run_id: int, command_id: int | None = None):
        self.id = run_id
        self.command_id = command_id
        self.cost_usd = 0.0

    def add_cost(self, usd: float) -> None:
        self.cost_usd += float(usd)


@contextmanager
def run(job: str, *, command_id: int | None = None):
    conn = dbmod.connect()
    try:
        # a process that died (killed, power cut) never closed its row; it would warn in `/status` for ever (audit 2026-10-14, #17)
        conn.execute("UPDATE runs SET ended_at=?, status='error', error='abandoned: the process died before it closed this run' "
                     "WHERE job=? AND status='running' AND started_at < ?",
                     (clock.utc_iso(), job, clock.utc_iso(clock.now_utc() - ABANDONED_AFTER)))
        cur = conn.execute(
            "INSERT INTO runs (job, started_at, status, command_id) VALUES (?, ?, 'running', ?)",
            (job, clock.utc_iso(), command_id)
        )
        conn.commit()
        r = Run(cur.lastrowid, command_id)
        try:
            with source_archive.session(conn, r.id):
                yield r
        except BaseException as exc:
            conn.execute(
                "UPDATE runs SET ended_at=?, status='error', cost_usd=?, error=? WHERE id=?",
                (clock.utc_iso(), r.cost_usd, f"{type(exc).__name__}: {exc}", r.id),
            )
            conn.commit()
            raise
        conn.execute(
            "UPDATE runs SET ended_at=?, status='ok', cost_usd=? WHERE id=?", (clock.utc_iso(), r.cost_usd, r.id)
        )
        conn.commit()
    finally:
        conn.close()


def job_main(job: str, work: Callable[[Run], str | None]) -> int:
    """Run a job by hand or from Hermes: print its message; on an error print an error message and return 1."""
    try:
        with run(job) as r:
            text = work(r)
    except Exception as exc:  # noqa: BLE001 — every error must reach Telegram
        print(notify.error(job, f"{type(exc).__name__}: {exc}"))
        traceback.print_exc(file=sys.stderr)
        return 1
    if text:
        print(text)
    return 0
