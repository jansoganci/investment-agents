"""Four orders of the same candidates, and which related posts each brings into the first places (docs/AGENT5_ORDER.md).

The posts are those of the recorded searches and never change; only their order does. Everything a result depends on was fixed before any
result was seen: `K`, `PROTECTED`, `TARGET`, how equal scores are ordered and which order counts as simpler."""

from __future__ import annotations

from collections import Counter
from fractions import Fraction

from research_prototypes.agent5_replay.inputs import Marks, NotMeasurable, Record
from research_prototypes.agent5_replay.replay import in_turn
from shared.radar import find

K = 60                                # reciprocal rank fusion
PROTECTED = 5                         # the first posts of every search that order D keeps
TARGET = Fraction(44, 48)             # the accepted target for the coal question: 44 of its 48 known related posts
DEPTHS = (10, 20, 50)                 # described only, no target
BASE = "A"
METHODS = {"A": "in turn, as today", "B": "all searches as one, BM25", "C": f"RRF, k={K}", "D": f"first {PROTECTED} of every search, then RRF, k={K}"}
# simplest first: of several that pass, the first is recommended


# --- the orders ------------------------------------------------------------------------------------------------------

def best_first(scores: dict[int, Fraction], days: dict[int, str]) -> list[int]:
    """By score; equal scores as `find` orders them: the newer day first, then the higher id."""
    newest = sorted(scores, key=lambda post: (days[post], post), reverse=True)
    return sorted(newest, key=lambda post: scores[post], reverse=True)


def rrf(lists: list[list[int]]) -> dict[int, Fraction]:
    """1 / (60 + rank) for every search that found the post, ranks from 1. Exact fractions: no two scores are equal by rounding."""
    scores: dict[int, Fraction] = {}
    for posts in lists:
        for rank, post in enumerate(posts, 1):
            scores[post] = scores.get(post, Fraction(0)) + Fraction(1, K + rank)
    return scores


def protected(lists: list[list[int]]) -> set[int]:
    return {post for posts in lists for post in posts[:PROTECTED]}


def one_search(archive: find.Archive, record: Record) -> list[int]:
    """All recorded searches in one question to `find`, which puts each in brackets of its own and joins them with OR."""
    try:
        found = archive.find([s["search"] for s in record.searches], since=record.since, until=record.until)
    except find.BadSearch:                                        # its message repeats the search
        raise NotMeasurable("the joined search cannot be read") from None
    return [r["id"] for r in found.results]


def order(method: str, lists: list[list[int]], days: dict[int, str], archive: find.Archive, record: Record) -> list[int]:
    """Every candidate, in the order of this method."""
    if method == "A":
        return in_turn(lists, len(days))
    if method == "B":
        return one_search(archive, record)
    scores = rrf(lists)
    if method == "C":
        return best_first(scores, days)
    kept = protected(lists)                                       # inside the kept posts the order is RRF too
    return best_first({n: scores[n] for n in kept}, days) + best_first({n: s for n, s in scores.items() if n not in kept}, days)


def same_posts(method: str, posts: list[int], candidates) -> None:
    """An order may not add, lose or repeat a candidate: then more than the order would differ."""
    missing, more = set(candidates) - set(posts), set(posts) - set(candidates)
    if missing or more or len(posts) != len(set(posts)):
        raise NotMeasurable(f"order {method} does not hold the same candidates: {len(missing)} missing, {len(more)} more, "
                            f"{len(posts) - len(set(posts))} repeated")


# --- measuring -------------------------------------------------------------------------------------------------------

def needed(related: int) -> int:
    """44 of 48. Should the number of known related posts change, the same share, rounded up."""
    return -(-related * TARGET.numerator // TARGET.denominator)


def _count(posts, marks: Marks) -> dict:
    """A post without a mark is unknown, never unrelated."""
    said = Counter("unknown" if n not in marks.related else "related" if marks.related[n] else "unrelated" for n in posts)
    return {"posts": sum(said.values()), **{k: said[k] for k in ("related", "unrelated", "unknown")}}


def _recall(posts, related: set[int]) -> dict:
    found = len(related & set(posts))
    return {"found": found, "of": len(related), "percent": round(100 * found / len(related), 1)}


def _part(group: set[int], first: set[int]) -> dict:
    return {"posts": len(group), "in_first": len(group & first)}


def measure(orders: dict[str, list[int]], met: dict[int, list[int]], marks: Marks, limit: int, names: dict[str, str] = METHODS) -> dict:
    """`met`: every candidate and the searches that found it. `names`: what the methods are called, for a caller with more than these four."""
    related = {n for n, yes in marks.related.items() if yes}
    base = set(orders[BASE][:limit])
    single = {n for n in related & base if len(met[n]) == 1}
    lost_today = {n for n in related if n in met} - base
    must = needed(len(related))
    methods = {}
    for method, posts in orders.items():
        first = set(posts[:limit])
        lost_single = sorted(single - first)
        enough = len(related & first) >= must
        methods[method] = {
            "name": names[method], "candidates": len(posts), "first_posts": posts[:limit], "first": _count(posts[:limit], marks), "recall": _recall(posts[:limit], related),
            "recall_at": {str(depth): _recall(posts[:depth], related) for depth in DEPTHS},
            "related_gained": sorted(related & first - base), "related_lost": sorted(related & base - first),
            "unknown_gained": sum(n not in marks.related for n in first - base),
            "single_search": {"in_base": len(single), "kept": len(single & first), "lost": lost_single,
                              "gained": sorted(n for n in related & first - base if len(met[n]) == 1)},
            "losses_of_base": {"posts": len(lost_today), "recovered": sorted(lost_today & first), "still_outside": sorted(lost_today - first)},
            "found_by_old_search": _part(related & marks.found_before, first),
            "missed_by_old_search": _part(related - marks.found_before, first),
            "target": {"needed": must, "reached": enough, "single_search_kept": not lost_single},
            "verdict": "PASS" if enough and not lost_single else "FAIL"}
    return {"limit": limit, "candidates": _count(met, marks), "related_not_found": len(related - set(met)),
            "base_losses": {"posts": len(lost_today), "found_by_several": sum(len(met[n]) > 1 for n in lost_today),
                            "found_by_one": sum(len(met[n]) == 1 for n in lost_today)},
            "methods": methods}


def recommended(results: dict) -> str | None:
    return next((m for m in METHODS if results["methods"][m]["verdict"] == "PASS"), None)
