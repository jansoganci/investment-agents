"""The recorded searches, run again on the same copy, and what became of every post known to be related. No model is asked.

`run` first rebuilds two lists on its own and only then looks at the record's: every post the searches found, in the order they were met
(`trail`), and the first posts taken in turn from each search (`sifted`). At the first difference it stops; nothing is analysed."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from research_prototypes.agent5_replay import inputs
from research_prototypes.agent5_replay.inputs import Marks, NotMeasurable, Record
from shared.radar import find


class Different(RuntimeError):
    """The replay is not the recorded run. `first` says where, in numbers only."""

    def __init__(self, check: str, **first):
        super().__init__(check)
        self.first = {"check": check, **first}


@dataclass
class Replay:
    lists: list[list[int]]            # the post ids of every search, best first
    met: dict[int, list[int]]         # post id → the searches (from 1) that found it, in the order the posts were met
    first: list[int]                  # the posts sorting saw, in order


# --- rebuilding ------------------------------------------------------------------------------------------------------

def search(archive: find.Archive, record: Record) -> tuple[list[list[int]], dict[int, str]]:
    """Every recorded search, one after the other, and the day of every post found."""
    lists, days = [], {}
    for n, wanted in enumerate(record.searches, 1):
        try:
            found = archive.find([wanted["search"]], since=record.since, until=record.until)
        except find.BadSearch:                                   # its message repeats the search
            raise NotMeasurable(f"the record's search {n} or its period cannot be read") from None
        lists.append([r["id"] for r in found.results])
        days.update((r["id"], r["day"]) for r in found.results)
    return lists, days


def in_order_met(lists: list[list[int]]) -> dict[int, list[int]]:
    met: dict[int, list[int]] = {}
    for n, posts in enumerate(lists, 1):
        for post in posts:
            met.setdefault(post, []).append(n)
    return met


def in_turn(lists: list[list[int]], limit: int) -> list[int]:
    """The best of every search, then the second of every search …, each post once, until `limit`."""
    taken: dict[int, None] = {}
    for place in range(max(map(len, lists), default=0)):
        for posts in lists:
            if place < len(posts):
                taken.setdefault(posts[place])
    return list(taken)[:limit]


# --- comparing -------------------------------------------------------------------------------------------------------

def _same_order(check: str, recorded: list[int], replayed: list[int]) -> None:
    for place in range(max(len(recorded), len(replayed))):
        a, b = (ids[place] if place < len(ids) else None for ids in (recorded, replayed))
        if a != b:
            raise Different(check, position=place + 1, recorded=a, replayed=b, recorded_length=len(recorded), replayed_length=len(replayed))


def compare(record: Record, replay: Replay, days: dict[int, str]) -> None:
    """Counts, then members of every search, then both orders. Raises at the first difference."""
    for n, (wanted, posts) in enumerate(zip(record.searches, replay.lists, strict=True), 1):
        if wanted["found"] != len(posts):
            raise Different("search_count", search=n, recorded=wanted["found"], replayed=len(posts))
        recorded = {post for post, kept in record.trail.items() if n in kept["searches"]}
        if recorded != set(posts):
            only_recorded, only_replayed = sorted(recorded - set(posts)), sorted(set(posts) - recorded)
            raise Different("search_members", search=n, recorded=(only_recorded or [None])[0], replayed=(only_replayed or [None])[0],
                            only_recorded=len(only_recorded), only_replayed=len(only_replayed))
    _same_order("trail_order", list(record.trail), list(replay.met))
    _same_order("sifted_order", list(record.sifted), replay.first)
    if record.matched != len(replay.met):
        raise Different("matched", recorded=record.matched, replayed=len(replay.met))
    for post, kept in record.trail.items():
        if kept["day"] != days[post]:
            raise Different("day_of_post", post=post)


def _consistent(record: Record) -> None:
    """Does what the record says about a post's way agree with itself?"""
    for post, kept in record.trail.items():
        verdict, stage = record.sifted.get(post), kept["stage"]
        fits = stage == inputs.OVER if verdict is None else stage == inputs.UNRELATED if verdict == "no" else stage in (
            inputs.NOT_READ, *inputs.READ_STAGES)
        if not fits:
            raise NotMeasurable(f"the record contradicts itself about post {post}")


# --- the analysis ----------------------------------------------------------------------------------------------------

def _usable(record: Record, marks: Marks, archive: find.Archive) -> None:
    if (marks.since, marks.until) != (record.since, record.until):
        raise NotMeasurable("the marks are for another period than the record")
    if " ".join(marks.question.split()) != " ".join(record.question.split()):
        raise NotMeasurable("the marks are for another question than the record")
    if marks.archive != record.archive:
        raise NotMeasurable("the marks were made on another copy than the record")
    if any(post not in archive.posts for post in marks.related):
        raise NotMeasurable("a marked post is not in the copy")
    if not any(marks.related.values()):
        raise NotMeasurable("no post is marked related")


def _known(posts, marks: Marks) -> dict:
    """A post without a mark is unknown, never unrelated."""
    count = Counter("unknown" if post not in marks.related else "related" if marks.related[post] else "unrelated" for post in posts)
    return {"posts": sum(count.values()), **{k: count[k] for k in ("related", "unrelated", "unknown")}}


def _way(post: int, record: Record, replay: Replay, marks: Marks) -> dict:
    by = replay.met.get(post, [])
    return {"id": post, "stage": record.trail[post]["stage"] if post in record.trail else "not_found", "found_before": post in marks.found_before,
            "found_by": len(by), "second_round_only": bool(by) and all(record.searches[n - 1]["round"] == 2 for n in by),
            "place_met": list(replay.met).index(post) + 1 if by else None,
            "place_first": replay.first.index(post) + 1 if post in replay.first else None,
            "ranks": [{"search": n, "round": record.searches[n - 1]["round"], "rank": replay.lists[n - 1].index(post) + 1,
                       "of": len(replay.lists[n - 1])} for n in by]}


def analyse(record: Record, replay: Replay, marks: Marks) -> dict:
    ways = [_way(post, record, replay, marks) for post in sorted(n for n, yes in marks.related.items() if yes)]
    second = [post for post, by in replay.met.items() if all(record.searches[n - 1]["round"] == 2 for n in by)]
    stages = lambda rows: {s: sum(w["stage"] == s for w in rows) for s in ("not_found", *inputs.STAGES)}        # noqa: E731
    calls: dict[str, dict] = {}
    for call in record.calls:
        kept = calls.setdefault(call["name"], {"calls": 0, "input": 0, "output": 0})
        kept["calls"], kept["input"], kept["output"] = kept["calls"] + 1, kept["input"] + call["input"], kept["output"] + call["output"]
    total = {k: sum(c[k] for c in calls.values()) for k in ("calls", "input", "output")}
    return {
        "marks": {"marked": len(marks.related), "related": len(ways), "owner_answers_applied": marks.owner_said,
                  "owner_changed": marks.owner_changed, "owner_answers_open": marks.owner_open, "provisional": marks.owner_open > 0},
        "candidates": _known(replay.met, marks), "first": _known(replay.first, marks),
        "searches": [{"search": n, "round": s["round"], **_known(posts, marks)} for n, (s, posts) in
                     enumerate(zip(record.searches, replay.lists), 1)],
        "related_by_stage": stages(ways),
        "found_before": {"posts": sum(w["found_before"] for w in ways), "by_stage": stages([w for w in ways if w["found_before"]])},
        "missed_before": {"posts": sum(not w["found_before"] for w in ways), "by_stage": stages([w for w in ways if not w["found_before"]])},
        "related_outside_first": [w["id"] for w in ways if w["stage"] == inputs.OVER],
        "second_round_only": {**_known(second, marks), "ids": second, "related_ids": sorted(p for p in second if marks.related.get(p)),
                              "in_first": _known([p for p in second if p in set(replay.first)], marks)},
        "tokens": {"by_call": {name: calls[name] for name in inputs.CALLS if name in calls}, **total, "all": total["input"] + total["output"]},
        "related_posts": ways,
    }


def run(archive: find.Archive, record: Record, limit: int, marks) -> dict:
    """`marks` is called only once the replay is the recorded run: {"verdict", "replay", "reason", "analysis"}."""
    out = {"verdict": "NOT MEASURABLE", "replay": {"result": "NOT MEASURABLE"}, "reason": None, "analysis": None}
    try:
        here = archive._extent()
        if here != record.archive:
            different = next(k for k in ("posts", "from", "to") if here[k] != record.archive[k])
            raise Different("archive", field=different, recorded=record.archive[different], replayed=here[different])
        lists, days = search(archive, record)
        replay = Replay(lists, in_order_met(lists), in_turn(lists, limit))
        compare(record, replay, days)
        out["replay"] = {"result": "PASS", "searches": len(lists), "candidates": len(replay.met), "first": len(replay.first), "limit": limit,
                         "posts": here["posts"], "since": record.since, "until": record.until}
        _consistent(record)
        known = marks()
        _usable(record, known, archive)
        out["analysis"] = analyse(record, replay, known)
        out["verdict"] = "PASS"
    except Different as error:
        out["verdict"], out["replay"], out["reason"] = "FAIL", {"result": "FAIL", "first_difference": error.first}, "the replay is not the recorded run"
    except NotMeasurable as error:
        out["reason"] = str(error)
    return out
