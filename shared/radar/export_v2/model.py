"""What the projection reads, independent of how the engine stores it. `source.py` fills it from SQLite; a test can fill it by
hand. Nothing here holds a title, a sentence or a passage of a post."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Article:
    id: str                     # the radar.v1 item id (SHA-256 of the address)
    day: str                    # the Istanbul day that decides whether it is in the window
    source: str


@dataclass(frozen=True)
class Attempt:
    """One row of the processing history of an article, oldest first in `Snapshot.attempts`."""
    status: str                 # started · ok · failed · not_sent · interrupted · not_attempted
    input_hash: str
    prompt_version: int
    schema_version: int
    created_at: str
    article_kind: str | None = None


@dataclass(frozen=True)
class Link:
    event_id: str
    claim_id: int
    relation: str               # first · development · same_report · related · removed
    decided_by: str


@dataclass
class Snapshot:
    """`articles`, `attempts` and `claims` are keyed by the local article number, which never leaves this machine.

    A claim is a dict in the shape the impact rules take: id, article, kind, attribution, state, reading, effect, cause,
    metric, change, happened_on, verdict, reasons, subjects, source_name (only whether one is there), source_class,
    article_kind, bare (a statement that opens no event). Only the claims of each article's current answer."""
    articles: dict[int, Article]
    attempts: dict[int, list[Attempt]] = field(default_factory=dict)
    claims: list[dict] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)                   # every link row, oldest first
    events: dict[str, int] = field(default_factory=dict)              # every event ever made → its first article
    event_articles: dict[str, set[int]] = field(default_factory=dict)  # every article that ever had a claim in it
    queued: set[int] = field(default_factory=set)
    paused_until: str | None = None
