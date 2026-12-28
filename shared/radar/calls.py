"""One question to the chosen executor, with everything that guards it: a paid call is set aside against Radar's ceiling
before it is made, a subscription that reached its limit is paused. Both enrichment steps (extraction and event linking) ask
through here, so there is one place where money or quota can be spent."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from shared import ai, clock
from shared.radar import budget
from shared.radar.executor import Answer, Failed, NotSent, QuotaExhausted


class Stop(Exception):
    """Nothing was asked and nothing more will be in this run. `reason` is stored, the message is shown."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


@dataclass
class Asker:
    executor: object
    ceiling: float
    quota_wait_hours: int
    max_calls: int                   # model calls in this run, extraction and linking together
    made: int = 0

    def paused_until(self, conn, now: datetime) -> datetime | None:
        row = conn.execute("SELECT resume_at FROM radar_ai_pauses WHERE executor = ? ORDER BY id DESC LIMIT 1",
                           (self.executor.name,)).fetchone()
        until = clock.parse_utc(row[0]) if row else None
        return until if until and until > now else None

    def ask(self, conn, run, system: str, payload: str, max_tokens: int, now: datetime, started) -> Answer:
        """`started()` writes the caller's "about to ask" row; it runs only when the call may be made. Raises `Stop` (nothing
        was sent) or `executor.Failed` (something was sent, no usable answer)."""
        until = self.paused_until(conn, now)
        if until:
            raise Stop("quota", f"paused until {clock.utc_iso(until)}: the {self.executor.name} limit was reached")
        if self.made >= self.max_calls:
            raise Stop("call_limit", f"the run's model-call limit is reached ({self.max_calls})")
        stamp = clock.utc_iso(now)
        paid, most = self.executor.billing == "paid", 0.0
        if paid:
            try:
                most = self.executor.worst_case(system, payload, max_tokens, conn)
            except (ai.AIError, budget.CostUnknown) as error:
                raise Stop("no_price", str(error)) from error
            fits, spent = budget.reserve(conn, run.id, most, self.ceiling, stamp)
            if not fits:
                raise Stop("ceiling", f"Radar's monthly AI limit is reached (${spent:.2f} of ${self.ceiling})")
        started()
        conn.commit()                    # no write is left open while a model is asked
        calls_before = budget.calls_so_far(conn)

        def settle(sent: bool) -> None:
            if paid:
                budget.settle(conn, run.id, most, calls_before, stamp, sent=sent)

        self.made += 1                   # an attempt counts, whatever comes of it
        try:
            answer = self.executor.ask(system, payload, max_tokens, run=run, conn=conn)
        except NotSent as error:
            settle(False)
            raise Stop("not_sent", str(error)) from error
        except QuotaExhausted as error:
            settle(False)
            until = error.resume_at or now + timedelta(hours=self.quota_wait_hours)
            conn.execute("INSERT INTO radar_ai_pauses (executor, resume_at, reason, run_id, created_at) VALUES (?, ?, ?, ?, ?)",
                         (self.executor.name, clock.utc_iso(until), "quota", run.id, stamp))
            conn.commit()
            raise Stop("quota", f"the {self.executor.name} limit is reached; paused until {clock.utc_iso(until)}") from error
        except Failed:
            settle(True)
            raise
        settle(True)
        return answer
