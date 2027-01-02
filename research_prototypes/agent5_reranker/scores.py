"""From a worker's scores to an order, and what is said about it (docs/AGENT5_RERANKER.md).

The counting is package 2's `orders.measure`, used as it is. Scores of two models are never compared or joined."""

from __future__ import annotations

import math

from research_prototypes.agent5_order import orders
from research_prototypes.agent5_replay.inputs import Marks, NotMeasurable

PASS, FAIL, NOT_MEASURABLE, NOT_RUN = "PASS", "FAIL", "NOT MEASURABLE", "NOT RUN"
MAX_SECONDS, MAX_MEMORY = 60, 2_000_000_000        # the accepted limits of the machine: loading included; bytes of the process at its highest


# --- scores ----------------------------------------------------------------------------------------------------------

def checked(given: list, names: dict[int, str]) -> dict[int, float]:
    """Post → score. Exactly one finite number for every candidate, or nothing at all: no part of an order is ever used."""
    posts, out = {name: post for post, name in names.items()}, {}
    for row in given:
        if not isinstance(row, dict) or set(row) != {"ref", "score"} or not isinstance(row["ref"], str):
            raise NotMeasurable("a score has another form")
        ref, score = row["ref"], row["score"]
        if ref not in posts:
            raise NotMeasurable("a score is for a text that was not given")
        if posts[ref] in out:
            raise NotMeasurable("a text has two scores")
        if isinstance(score, bool) or not isinstance(score, (int, float)) or abs(score) > 1e300 or not math.isfinite(score):
            raise NotMeasurable("a score is not a finite number")
        out[posts[ref]] = float(score)
    if len(out) != len(posts):
        raise NotMeasurable(f"{len(posts) - len(out)} candidates have no score")
    return out


def compared(one: dict[int, float], two: dict[int, float], days: dict[int, str], limit: int) -> dict:
    """Two runs of the same model on the same texts."""
    a, b = orders.best_first(one, days), orders.best_first(two, days)
    return {"scores_different": sum(one[n] != two[n] for n in one), "largest_difference": max((abs(one[n] - two[n]) for n in one), default=0.0),
            "places_different": sum(x != y for x, y in zip(a, b)), "first_members_different": len(set(a[:limit]) ^ set(b[:limit])) // 2,
            "first_places_different": sum(x != y for x, y in zip(a[:limit], b[:limit]))}


# --- described only, never part of a verdict --------------------------------------------------------------------------

def pairwise(order: list[int], marks: Marks, scores: dict[int, float] | None = None) -> dict:
    """Of all pairs of one related and one unrelated candidate: in how many does the related one stand higher in the final order? Unknown posts are
    left out. Equal scores get no half point: the order decides them too, as in every other method, and `equal_scores` counts such pairs."""
    yes, no = ([n for n in order if marks.related.get(n) is wanted] for wanted in (True, False))
    place, pairs = {n: i for i, n in enumerate(order)}, len(yes) * len(no)
    higher = sum(place[a] < place[b] for a in yes for b in no)
    return {"pairs": pairs, "related_higher": higher, "percent": round(100 * higher / pairs, 1) if pairs else None,
            "equal_scores": None if scores is None else sum(scores[a] == scores[b] for a in yes for b in no)}


def described(found: dict[str, list[int]], met: dict[int, list[int]], marks: Marks, limit: int, scores: dict[str, dict[int, float]]) -> dict:
    """What package 2's table does not hold."""
    first, base = {m: set(posts[:limit]) for m, posts in found.items()}, set(found[orders.BASE][:limit])
    related = sorted(n for n, yes in marks.related.items() if yes and n in met)
    several = {n for n in related if len(met[n]) > 1}
    places = {m: {n: i for i, n in enumerate(posts, 1)} for m, posts in found.items()}
    ranks = lambda posts: {str(n): {m: places[m][n] for m in found} for n in posts}                                     # noqa: E731
    return {"methods": {m: {"pairwise": pairwise(posts, marks, scores.get(m)),
                            "several_searches": {"in_base": len(several & base), "kept": len(several & base & first[m]), "lost": sorted(several & base - first[m]),
                                                 "gained": sorted(several & first[m] - base)},
                            "unknown_gained": sorted(n for n in first[m] - base if n not in marks.related)} for m, posts in found.items()},
            "single_search_places": ranks(n for n in related if len(met[n]) == 1),
            "outside_first_in_all_of_package_2": ranks(n for n in related if not any(n in first[m] for m in orders.METHODS)),
            "first_in_common": {a: {b: len(first[a] & first[b]) for b in found} for a in found}}


# --- verdicts --------------------------------------------------------------------------------------------------------

def _whole(value, least: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= least


FIGURES = {"cold_seconds": lambda v: _whole(v, 1) or isinstance(v, float) and math.isfinite(v) and v > 0, "peak_memory_bytes": lambda v: _whole(v, 1),
           "swap_before_bytes": lambda v: _whole(v, 0), "swap_after_bytes": lambda v: _whole(v, 0), "jobs_undisturbed": lambda v: isinstance(v, bool)}


# what is kept of one process. "outside" is the watcher's word, "own" the worker's. Both read the same counter of macOS at other moments
PROCESS = ("state", "seconds", "own_seconds", "seconds_apart", "outside_peak_bytes", "own_peak_bytes", "peak_bytes_apart", "swap_before_bytes", "swap_after_bytes",
           "swap_rise_bytes")


def limits() -> dict:
    return {"seconds": MAX_SECONDS, "memory_bytes": MAX_MEMORY}


def process(watched: dict, seconds: float, own_seconds: float | None = None, own_peak: int | None = None) -> dict:
    """One process, with the worker's figures beside the watcher's. `watched`: `watch.Ended.figures`, or less when something was not seen."""
    outside = watched.get("outside_peak_bytes")
    return {"state": watched.get("state"), "seconds": seconds, "own_seconds": own_seconds, "seconds_apart": None if own_seconds is None else seconds - own_seconds,
            "outside_peak_bytes": outside, "own_peak_bytes": own_peak, "peak_bytes_apart": outside - own_peak if _whole(outside, 1) and _whole(own_peak, 1) else None,
            **{name: watched.get(name) for name in ("swap_before_bytes", "swap_after_bytes", "swap_rise_bytes")}}


def swap_rise(processes: list[dict]) -> int | None:
    """The largest growth of swap that was seen: inside a process, from its start to its end, and from its end to the start of the next one. 0 only when
    every figure is there and none is higher than one before it; None when none grew but one is missing."""
    rises, last = [], None
    for n, one in enumerate(processes):
        before, after, rise = (one.get(k) if _whole(one.get(k), 0) else None for k in ("swap_before_bytes", "swap_after_bytes", "swap_rise_bytes"))
        rises += [rise, None if None in (before, after) else after - before]
        if n:
            rises.append(None if None in (last, before) else before - last)
        last = after
    top = max((r for r in rises if r is not None), default=0)
    return top if top > 0 else None if None in rises or not rises else 0


def together(processes: list[dict]) -> dict:
    """The figures for `hardware` from all processes of a run. Memory: the highest of all valid peaks, **never a sum**, because the watcher and the worker look at
    the same memory. A missing figure leaves a gap, unless another one already breaks the limit: that stays true whatever the missing one was. A process that
    did not end has no word of its own, so a run with one never has every figure."""
    first = processes[0] if processes else {}
    whole = first.get("state") not in ("stopped", "crashed", "not started")               # else its seconds are only the least it would have taken
    peaks = [one.get(k) if _whole(one.get(k), 1) else None for one in processes for k in ("outside_peak_bytes", "own_peak_bytes")]
    peak, cold = max((p for p in peaks if p is not None), default=None), first.get("seconds") if FIGURES["cold_seconds"](first.get("seconds")) else None
    return {"cold_seconds": cold if cold is not None and (whole or cold > MAX_SECONDS) else None,
            "peak_memory_bytes": peak if peak is not None and (None not in peaks or peak > MAX_MEMORY) else None,
            "swap_before_bytes": first.get("swap_before_bytes"), "swap_after_bytes": processes[-1].get("swap_after_bytes") if processes else None,
            "swap_rise_bytes": swap_rise(processes), "jobs_undisturbed": None}


def hardware(measured: dict | None) -> str:
    """`measured`: a value for each of FIGURES. What is no possible measurement (NaN, infinite, negative, another type) counts as missing. One limit that
    is really broken is enough to fail; a figure that is missing is never a pass. `together` adds `swap_rise_bytes`, which then must be 0."""
    if measured is None:
        return NOT_RUN
    if not isinstance(measured, dict):
        return NOT_MEASURABLE
    rise = measured.get("swap_rise_bytes", 0)
    rise = rise if _whole(rise, 0) else None
    seconds, memory, before, after, calm = (v if (v := measured.get(name)) is not None and real(v) else None for name, real in FIGURES.items())
    if (seconds is not None and seconds > MAX_SECONDS or memory is not None and memory > MAX_MEMORY
            or None not in (before, after) and after > before or rise is not None and rise > 0 or calm is False):
        return FAIL
    return NOT_MEASURABLE if None in (seconds, memory, before, after, rise, calm) else PASS


def eligible(synthetic: bool, history: str, ranking: str, quality: str, machine: str) -> str:
    """May the owner consider this model? Only a real one with every part passed."""
    parts = (ranking, quality, machine)
    if synthetic or ranking != PASS:
        return NOT_RUN if ranking == NOT_RUN else NOT_MEASURABLE
    if FAIL in parts:
        return FAIL
    return PASS if set(parts) == {PASS} and history == PASS else NOT_MEASURABLE
