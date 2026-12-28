"""Who answers the enrichment's questions. The engine (enrich.py, events.py) knows only this interface, so a provider is added
here and nowhere else.

    executor.name                   as chosen in `radar.enrich.executor`
    executor.billing                "paid" (dollars per call; Radar's ceiling applies) or "subscription" (no charge per call)
    executor.model(conn)            what is recorded with each answer
    executor.worst_case(...)        the most the next call can cost, in dollars (a subscription: not asked)
    executor.ask(...)               one request: an Answer, or one of the errors below

A run has one executor and no fallback: nothing here ever moves a subscription run to a paid API. A subscription executor raises
`QuotaExhausted` when the plan's limit is reached; the engine then pauses and takes the work up in a later run.

Only the paid API executor exists. Subscription execution is not built: it needs its own approval."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from shared import ai
from shared.radar import budget

JOB = "extract"          # the model job in settings.yaml the API executor uses (one entry, no fallback)


class NotSent(Exception):
    """Nothing was asked (the program's monthly limit, no key). The try is not counted."""


class Failed(Exception):
    """Something was asked and there is no usable answer. `cut` = the fault is this one input (the answer hit the token limit)."""

    def __init__(self, message: str = "", *, cut: bool = False):
        super().__init__(message)
        self.cut = cut


class QuotaExhausted(Exception):
    """The subscription's limit is reached. `resume_at` when the provider says it, else None."""

    def __init__(self, message: str = "", *, resume_at: datetime | None = None):
        super().__init__(message)
        self.resume_at = resume_at


@dataclass
class Answer:
    text: str
    model: str            # "provider:model"


class ApiExecutor:
    """A paid API through `shared.ai`: the first model of the `extract` job only, one request per call."""

    name = "api"
    billing = "paid"

    def model(self, conn) -> str:
        entry = ai.chain(JOB, conn)[0]
        return f"{entry['provider']}:{entry['model']}"

    def worst_case(self, system: str, payload: str, max_tokens: int, conn) -> float:
        return budget.worst_case(JOB, system, payload, max_tokens, conn)

    def ask(self, system: str, payload: str, max_tokens: int, *, run, conn) -> Answer:
        try:
            reply = ai.call(JOB, payload, system=system, run=run, conn=conn, max_tokens=max_tokens, only_first=True, retries=0)
        except ai.AIError as error:
            if not error.outcomes:
                raise NotSent(str(error)) from error
            raise Failed(str(error), cut=error.only_cut) from error
        return Answer(reply.text, f"{reply.provider}:{reply.model}")


EXECUTORS = {"api": ApiExecutor}


def chosen(name) -> ApiExecutor | None:
    """The executor of `radar.enrich.executor`, or None when none is chosen or the name is unknown."""
    make = EXECUTORS.get(str(name or "").strip().lower())
    return make() if make else None
