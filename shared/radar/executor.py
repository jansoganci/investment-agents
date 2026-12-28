"""Who answers the enrichment's questions. The engine (enrich.py, events.py) knows only this interface, so a provider is added
here and nowhere else.

    executor.name                   as chosen in `radar.enrich.executor`
    executor.billing                "paid" (dollars per call; Radar's ceiling applies) or "subscription" (no charge per call)
    executor.problem()              why nothing can be asked at all, or None
    executor.model(conn)            the model that would answer
    executor.worst_case(...)        paid only: the most the next call can cost, in dollars
    executor.ask(...)               one request: an Answer, or one of the errors below

A run has one executor and no fallback: nothing here ever moves a subscription run to a paid API. A subscription executor raises
`QuotaExhausted` when the plan's limit is reached; the engine then pauses and takes the work up in a later run."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from shared import ai
from shared.radar import budget

JOB = "extract"          # the model job in settings.yaml the API executor uses (one entry, no fallback)


class NotSent(Exception):
    """Nothing was asked (the program's monthly limit, no key, no login). The try is not counted."""


class Failed(Exception):
    """Something was asked and there is no usable answer. The input is at fault when `cut` (the answer hit the token limit) or
    `content` (the answer had to be thrown away because of what the input made the model do); else the provider or the machine."""

    def __init__(self, message: str = "", *, cut: bool = False, content: bool = False):
        super().__init__(message)
        self.cut = cut
        self.content = content


class QuotaExhausted(Exception):
    """The subscription's limit is reached. `resume_at` when the provider says it, else None."""

    def __init__(self, message: str = "", *, resume_at: datetime | None = None):
        super().__init__(message)
        self.resume_at = resume_at


@dataclass
class Answer:
    text: str
    model: str            # "provider:model"
    input_tokens: int | None = None
    cached_input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    asked: str | None = None       # the model asked for, when `model` can differ from it
    effort: str | None = None      # reasoning effort, when it was set

    @property
    def recorded(self) -> str:
        return f"{self.model} ({self.effort})" if self.effort else self.model

    @property
    def another_model(self) -> bool:
        return bool(self.asked) and self.model != self.asked


class ApiExecutor:
    """A paid API through `shared.ai`: the first model of the `extract` job only, one request per call."""

    name = "api"
    billing = "paid"

    def problem(self) -> str | None:
        return None

    def model(self, conn) -> str:
        entry = ai.chain(JOB, conn)[0]
        return f"{entry['provider']}:{entry['model']}"

    def worst_case(self, system: str, payload: str, max_tokens: int, conn) -> float:
        return budget.worst_case(JOB, system, payload, max_tokens, conn)

    def ask(self, system: str, payload: str, max_tokens: int, *, schema: dict, run, conn) -> Answer:
        try:
            reply = ai.call(JOB, payload, system=system, run=run, conn=conn, max_tokens=max_tokens, only_first=True, retries=0)
        except ai.AIError as error:
            if not error.outcomes:
                raise NotSent(str(error)) from error
            raise Failed(str(error), cut=error.only_cut) from error
        return Answer(reply.text, f"{reply.provider}:{reply.model}", reply.input_tokens, output_tokens=reply.output_tokens)


def chosen(settings: dict):
    """The executor of `radar.enrich.executor`, or None when none is chosen or the name is unknown."""
    name = str(settings.get("executor") or "").strip().lower()
    if name == "api":
        return ApiExecutor()
    if name == "codex":
        from shared.radar.codex import CodexExecutor      # here: codex.py takes the errors above from this module
        return CodexExecutor(settings["codex"])
    return None
