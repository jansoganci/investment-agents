"""Which Counter run stands for a week (EXPORT_PLAN 1.4, owner decision 1)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from agents.counter.count import cfg as counter_cfg
from shared import clock
from shared.export import weeks


@dataclass
class Pick:
    week: str
    status: str                       # ok | empty | no_run
    run_at: str | None = None         # the counts rows' run_at (empty: the Counter's runs.started_at)
    from_chain: bool = False          # True when the run is the one inside the week's ok Sunday chain

    @property
    def window(self) -> tuple[str | None, str | None]:
        if self.run_at is None:
            return None, None
        to = clock.parse_utc(self.run_at)
        return clock.utc_iso(to - timedelta(days=int(counter_cfg()["window_days"]))), self.run_at


def _counter_in(conn, start: str, end: str, end_inclusive: bool):
    op = "<=" if end_inclusive else "<"
    return conn.execute(
        f"SELECT started_at, ended_at FROM runs WHERE job = 'counter' AND status = 'ok' AND started_at >= ? AND started_at {op} ? "
        "ORDER BY started_at DESC LIMIT 1", (start, end)).fetchone()


def chain_run(conn, week: str):
    """(started_at, ended_at) of the latest ok Sunday chain that started in the week, or None."""
    start, end = weeks.bounds(week)
    return conn.execute(
        "SELECT started_at, ended_at FROM runs WHERE job = 'sunday' AND status = 'ok' AND started_at >= ? AND started_at < ? "
        "ORDER BY started_at DESC LIMIT 1", (start, end)).fetchone()


def pick_run(conn, week: str, chain_only: bool = False) -> Pick | None:
    """The week's run. With `chain_only`, None when no ok chain (with an ok Counter step) started in the week."""
    counter, from_chain = None, False
    chain = chain_run(conn, week)
    if chain is not None and chain[1] is not None:
        counter = _counter_in(conn, chain[0], chain[1], end_inclusive=True)
        from_chain = counter is not None
    if chain_only and not from_chain:
        return None
    if counter is None:
        counter = _counter_in(conn, *weeks.bounds(week), end_inclusive=False)
    if counter is None:
        return Pick(week, "no_run")
    started, ended = counter
    run_at = conn.execute("SELECT max(run_at) FROM counts WHERE run_at >= ? AND run_at <= ?",
                          (started, ended or started)).fetchone()[0]
    if run_at is None:
        return Pick(week, "empty", started, from_chain)
    return Pick(week, "ok", run_at, from_chain)
