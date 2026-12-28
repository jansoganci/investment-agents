"""One question to the chosen executor, with everything that guards it: a paid call is set aside against Radar's ceiling
before it is made, a subscription that reached its limit is paused. Both enrichment steps (extraction and event linking) ask
through here, so there is one place where money or quota can be spent."""

from __future__ import annotations

import time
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
    blocked: str = ""                # why this run asks nothing more

    def paused_until(self, conn, now: datetime) -> datetime | None:
        row = conn.execute("SELECT resume_at FROM radar_ai_pauses WHERE executor = ? ORDER BY id DESC LIMIT 1",
                           (self.executor.name,)).fetchone()
        until = clock.parse_utc(row[0]) if row else None
        return until if until and until > now else None

    def _record(self, conn, run, purpose: str, articles: int, outcome: str, seconds: float, stamp: str, answer=None) -> None:
        """What each call used: the measure of subscription consumption and throughput."""
        used = (answer.input_tokens, answer.cached_input_tokens, answer.output_tokens, answer.reasoning_tokens) if answer else (None,) * 4
        conn.execute("INSERT INTO radar_executor_calls (executor, model, requested_model, effort, purpose, articles, outcome, "
                     "input_tokens, cached_input_tokens, output_tokens, reasoning_tokens, seconds, run_id, created_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (self.executor.name, answer.model if answer else None, self.executor.model(conn),
                      getattr(self.executor, "effort", None), purpose, articles, outcome, *used, round(seconds, 1), run.id, stamp))
        conn.commit()

    def ask(self, conn, run, system: str, payload: str, max_tokens: int, now: datetime, started, *, schema: dict,
            purpose: str, articles: int = 1) -> Answer:
        """`started()` writes the caller's "about to ask" row; it runs only when the call may be made. Raises `Stop` (nothing
        was sent) or `executor.Failed` (something was sent, no usable answer)."""
        until = self.paused_until(conn, now)
        if until:
            raise Stop("quota", f"paused until {clock.utc_iso(until)}: the {self.executor.name} limit was reached")
        if self.blocked:
            raise Stop("other_model", self.blocked)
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
        began = time.monotonic()

        def record(outcome: str, answer=None) -> None:
            self._record(conn, run, purpose, articles, outcome, time.monotonic() - began, stamp, answer)

        try:
            answer = self.executor.ask(system, payload, max_tokens, schema=schema, run=run, conn=conn)
        except NotSent as error:
            settle(False)
            raise Stop("not_sent", str(error)) from error
        except QuotaExhausted as error:
            settle(False)
            record("quota")
            until = error.resume_at or now + timedelta(hours=self.quota_wait_hours)
            conn.execute("INSERT INTO radar_ai_pauses (executor, resume_at, reason, run_id, created_at) VALUES (?, ?, ?, ?, ?)",
                         (self.executor.name, clock.utc_iso(until), "quota", run.id, stamp))
            conn.commit()
            raise Stop("quota", f"the {self.executor.name} limit is reached; paused until {clock.utc_iso(until)}") from error
        except Failed:
            settle(True)
            record("failed")
            raise
        settle(True)
        record("ok", answer)
        if answer.another_model:           # this answer is kept and named for what it is; no more quota goes to it
            self.blocked = f"another model answered: {answer.model}, asked for {answer.asked}; nothing more was asked"
        return answer
