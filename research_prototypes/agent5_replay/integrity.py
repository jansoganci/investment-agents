"""Can this record have been written by one whole run of Agent 5? Asked only once the replay is the recorded run.

The parts of a record follow from each other (`answer` in agents/interpretation/ask.py at 0470d76): the verdicts say what could be read, what was
read and claimed says how far each post came, and all of it says which model calls were made. Nothing here counts on a fixed number of
calls: a run ends early when nothing is found or related, and some questions are asked only when they are needed."""

from __future__ import annotations

from research_prototypes.agent5_replay import inputs
from research_prototypes.agent5_replay.inputs import Record

SIFT_BATCH = 25                       # posts in one sorting call


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise inputs.NotMeasurable(f"the record contradicts itself: {message}")


def check(record: Record, max_read: int) -> None:
    ready = sorted((n for n, verdict in record.sifted.items() if verdict != "no"), key=lambda n: record.sifted[n] != "yes")
    _need(set(record.read) <= set(ready), "a post was read that sorting had not let through")
    _need(len(record.read) == min(len(ready), max_read), "the number of posts read does not fit the posts sorting let through")
    _need(len(ready) > max_read or record.read == ready, "the posts read are not in the order of sorting, though none had to be chosen")
    _claims(record)
    for post, kept in record.trail.items():
        _need(kept["stage"] == stage(post, record), f"the stage of post {post} does not follow from its other parts")
    _need([call["name"] for call in record.calls] == calls(record, len(ready), max_read), "its model calls are not those of such a run")


def _claims(record: Record) -> None:
    """A claim that is shown, or got as far as a check of its quote, stands on a post that was read."""
    _need([c["id"] for c in record.claims] == list(range(1, len(record.claims) + 1)), "the claims are not numbered as they are shown")
    _need(all(c["post"] in record.read for c in record.claims), "a claim rests on a post that was not read")
    for c in record.dropped:
        was_read = c["post"] in record.read
        _need(was_read or c["problem"] in inputs.BEFORE_THE_POST, "a removed claim was checked against a post that was not read")
        _need(not was_read or c["problem"] != "post_unknown", "a removed claim calls a post unknown that was read")


def stage(post: int, record: Record) -> str:
    """How far a post came. A post with a shown claim counts as shown, whatever else of it was removed."""
    if post not in record.sifted:
        return inputs.OVER
    if record.sifted[post] == "no":
        return inputs.UNRELATED
    if post not in record.read:
        return inputs.NOT_READ
    if any(c["post"] == post for c in record.claims):
        return inputs.SHOWN
    return inputs.REMOVED if any(c["post"] == post for c in record.dropped) else inputs.NO_CLAIM


def calls(record: Record, ready: int, max_read: int) -> list[str]:
    """The model calls of such a run, in order."""
    out = ["plan", "more", *["sift"] * -(-len(record.sifted) // SIFT_BATCH)]
    if ready > max_read:
        out.append("pick")
    if ready:
        out.append("read")
    if record.claims or any(c["problem"] == "not_supported" for c in record.dropped):       # one came past the code checks
        out.append("check")
    if record.claims:
        out.append("interpret")
    return out
