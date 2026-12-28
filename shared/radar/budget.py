"""Radar's money: one monthly ceiling for all of Radar's AI calls (`radar.ai.monthly_max_usd`), inside the program-wide
`budget.ai_monthly_max_usd`.

Before a call its worst case is set aside in `radar_ai_spend`; when the real cost is known the difference is booked. The check
and the reservation are one write, so two Radar jobs that run at once cannot pass the ceiling together. Where no worst case can
be given, nothing is asked."""

from __future__ import annotations

from datetime import datetime

from shared import ai, clock

OVERHEAD_TOKENS = 1000           # the chat template around the two messages


class CostUnknown(Exception):
    """No safe upper bound for the price of the next call: it is not made."""


def month_spend(conn, now: datetime | None = None) -> float:
    """Radar's dollars of this month: what calls cost, plus the worst case of every call whose cost was never learnt."""
    start = (now or clock.now_utc()).strftime("%Y-%m-01")
    return conn.execute("SELECT coalesce(sum(usd), 0) FROM radar_ai_spend WHERE created_at >= ?", (start,)).fetchone()[0]


def worst_case(job: str, system: str, payload: str, max_tokens: int, conn) -> float:
    """The most one call can cost at the prices in settings.yaml. A call is one request to the first model of the job (no
    fallback, no automatic resend). A token is at least one byte of text, so the bytes are an upper bound of the input; the
    answer is capped at `max_tokens`."""
    entry = ai.chain(job, conn)[0]
    if entry["provider"] == "openrouter":
        raise CostUnknown(f"the price of {entry['model']} through OpenRouter depends on the host that serves it")
    price_in, price_out, estimated = ai.price_of(entry["model"])
    if estimated:
        raise CostUnknown(f"settings.yaml has no price for {entry['model']}")
    tokens_in = len(system.encode("utf-8")) + len(payload.encode("utf-8")) + OVERHEAD_TOKENS
    return (tokens_in * price_in + max_tokens * price_out) / 1_000_000


def _book(conn, run_id, kind: str, usd: float, stamp: str) -> None:
    conn.execute("INSERT INTO radar_ai_spend (run_id, kind, usd, created_at) VALUES (?, ?, ?, ?)", (run_id, kind, usd, stamp))


def reserve(conn, run_id, usd: float, ceiling: float, stamp: str) -> tuple[bool, float]:
    """(set aside?, the month's spend before it). Committed at once: a killed run leaves the money counted."""
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")          # no second writer between the check and the row
    try:
        spent = month_spend(conn, clock.parse_utc(stamp))
        fits = spent + usd <= ceiling
        if fits:
            _book(conn, run_id, "reserved", usd, stamp)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return fits, spent


def calls_so_far(conn) -> int:
    """The newest `ai_calls` row, so that `settle` can find the rows of the call that follows."""
    return conn.execute("SELECT coalesce(max(id), 0) FROM ai_calls").fetchone()[0]


def settle(conn, run_id, reserved: float, calls_before: int, stamp: str, *, sent: bool) -> None:
    """Replace the reservation with the real cost, when it is known for every billed answer. Else the reservation stays."""
    costs = [r[0] for r in conn.execute("SELECT cost_usd FROM ai_calls WHERE run_id = ? AND id > ?", (run_id, calls_before))]
    if not sent:
        _book(conn, run_id, "settled", -reserved, stamp)
    elif costs and all(cost is not None for cost in costs):
        _book(conn, run_id, "settled", sum(costs) - reserved, stamp)
