"""Scores, orders and verdicts on lists checked by hand."""

import itertools
import math

import pytest

from research_prototypes.agent5_order import orders
from research_prototypes.agent5_replay import inputs, replay
from research_prototypes.agent5_reranker import command, scores
from tests.research_prototypes.agent5_order.test_agent5_order import marks

NAMES = {11: "c1", 12: "c2", 13: "c3"}
GOOD = {"cold_seconds": 60, "peak_memory_bytes": 2_000_000_000, "swap_before_bytes": 5, "swap_after_bytes": 5, "jobs_undisturbed": True}


def rows(*values):
    return [{"ref": f"c{n}", "score": v} for n, v in enumerate(values, 1)]


def test_every_candidate_gets_its_own_score_whatever_the_order_of_the_answer():
    assert scores.checked(rows(0.5, -3, 2.0)[::-1], NAMES) == {11: 0.5, 12: -3.0, 13: 2.0}
    close = (0.123456789012345, 0.123456789012346, 0.123456789012344)
    assert tuple(scores.checked(rows(*close), NAMES).values()) == close                           # not rounded


@pytest.mark.parametrize("given, words", [
    (rows(1, 2), "1 candidates have no score"), ([], "3 candidates have no score"), (rows(1, 2, 3, 4), "not given"), (rows(1, 2, 3) + rows(1), "two scores"),
    (rows(1, 2) + rows(1), "two scores"), (rows(1, 2, math.nan), "finite"), (rows(1, 2, math.inf), "finite"), (rows(1, 2, -math.inf), "finite"),
    (rows(1, 2, True), "finite"), (rows(1, 2, False), "finite"), (rows(1, 2, "3"), "finite"), (rows(1, 2, None), "finite"), (rows(1, 2, 10 ** 400), "finite"),
    ([{"ref": "c1"}], "form"), ([["c1", 1]], "form"), ([{"ref": 1, "score": 1}], "form"), ([{"ref": "c1", "score": 1, "why": "x"}], "form")])
def test_one_wrong_score_and_there_is_no_order_at_all(given, words):
    with pytest.raises(inputs.NotMeasurable, match=words):
        scores.checked(given, NAMES)


def test_equal_scores_newer_day_then_higher_id_and_no_rounding():
    days = {1: "2026-12-05", 2: "2026-12-09", 3: "2026-12-05", 4: "2026-12-01"}
    assert orders.best_first({1: 0.5, 2: 0.5, 3: 0.5, 4: 0.5}, days) == [2, 3, 1, 4]
    assert orders.best_first({1: 0.5, 2: 0.5, 3: 0.5, 4: 0.5 + 1e-15}, days)[0] == 4


def test_two_runs_are_compared_in_four_ways():
    days = dict.fromkeys(range(1, 7), "2026-12-01")
    one = {n: float(10 - n) for n in range(1, 7)}
    same = {"scores_different": 0, "largest_difference": 0.0, "places_different": 0, "first_members_different": 0, "first_places_different": 0}
    assert scores.compared(one, one, days, 3) == same
    assert scores.compared(one, {**one, 1: 9.25}, days, 3) == {**same, "scores_different": 1, "largest_difference": 0.25}
    assert scores.compared(one, {**one, 5: 4.0, 6: 5.0}, days, 3) == {**same, "scores_different": 2, "largest_difference": 1.0, "places_different": 2}
    assert scores.compared(one, {**one, 1: 8.0, 2: 9.0}, days, 3) == {**same, "scores_different": 2, "largest_difference": 1.0, "places_different": 2, "first_places_different": 2}
    assert scores.compared(one, {**one, 3: 6.0, 4: 7.0}, days, 3)["first_members_different"] == 1


def test_pairs_of_related_and_unrelated_posts():
    known = marks([1, 2], [3, 4])
    assert scores.pairwise([1, 9, 3, 2, 8, 4], known) == {"pairs": 4, "related_higher": 3, "percent": 75.0, "equal_scores": None}
    assert scores.pairwise([9, 1, 3, 8, 2, 4], known)["percent"] == 75.0                          # unknown posts move nothing
    assert scores.pairwise([1, 2, 3, 4], known)["percent"] == 100.0 and scores.pairwise([3, 4, 1, 2], known)["percent"] == 0.0
    equal = scores.pairwise([1, 3, 2, 4], known, {1: 1.0, 2: 0.5, 3: 0.5, 4: 0.0})
    assert equal == {"pairs": 4, "related_higher": 3, "percent": 75.0, "equal_scores": 1}          # no half points


@pytest.mark.parametrize("known", [marks([1, 2]), marks([], [1, 2]), marks([])])
def test_without_both_kinds_there_are_no_pairs_and_no_percent(known):
    assert scores.pairwise([1, 2, 3], known) == {"pairs": 0, "related_higher": 0, "percent": None, "equal_scores": None}


def six(lists, **changed):
    a, c = replay.in_turn(lists, 999), orders.best_first(orders.rrf(lists), dict.fromkeys(range(1, 999), "2026-12-01"))
    return {"A": a, "B": c, "C": c, "D": a, "E": a, "F": c, **changed}


def test_what_package_2_does_not_tell():
    lists = [[1, 2, 3, 4], [5, 2, 4, 6]]                                                        # A: 1 5 2 3 4 6; C: 2 4 5 1 3 6
    found, met, known = six(lists, E=[4, 6, 5, 3, 2, 1]), replay.in_order_met(lists), marks([1, 2, 4, 6], [3])
    d = scores.described(found, met, known, 3, {})
    assert d["methods"]["E"]["several_searches"] == {"in_base": 1, "kept": 0, "lost": [2], "gained": [4]} and d["methods"]["E"]["unknown_gained"] == []
    assert scores.described(six(lists, E=[3, 4, 6, 5, 2, 1]), met, marks([1]), 3, {})["methods"]["E"]["unknown_gained"] == [3, 4, 6]
    assert d["single_search_places"] == {"1": {"A": 1, "B": 4, "C": 4, "D": 1, "E": 6, "F": 4}, "6": {"A": 6, "B": 6, "C": 6, "D": 6, "E": 2, "F": 6}}
    assert list(d["outside_first_in_all_of_package_2"]) == ["6"]                               # E brings it: that is the point of the list
    assert d["first_in_common"]["A"] == {"A": 3, "B": 2, "C": 2, "D": 3, "E": 1, "F": 2} and d["first_in_common"]["E"]["A"] == 1


@pytest.mark.parametrize("inside, keeps, verdict", [(44, True, "PASS"), (43, True, "FAIL"), (48, False, "FAIL")])
def test_the_quality_rule_is_package_2s_at_its_edge(inside, keeps, verdict):
    first, rest = list(range(1, 101)), list(range(101, 200))
    related = [*first[:inside], *rest[:48 - inside]] if keeps else [*first[:47], 199]
    met = {n: [1] if n == 199 else [1, 2] for n in first + rest}
    found = {**dict.fromkeys("ABCD", [199, *first[60:], *rest[:-1], *first[:60]]), "E": first + rest}
    m = orders.measure(found, met, marks(related), 100, command.NAMES)["methods"]["E"]
    assert (m["verdict"], m["target"]["needed"]) == (verdict, 44) and m["name"] == "ModernBERT-TR reranker"
    assert m["single_search"]["lost"] == ([] if keeps else [199])


# --- verdicts

def test_the_machine_passes_only_with_every_figure_inside_its_limit():
    assert scores.hardware(GOOD) == "PASS" and scores.hardware(None) == "NOT RUN"
    for name in GOOD:
        assert scores.hardware({**GOOD, name: None}) == "NOT MEASURABLE"
        assert scores.hardware({k: v for k, v in GOOD.items() if k != name}) == "NOT MEASURABLE"
    assert scores.hardware({}) == "NOT MEASURABLE"


@pytest.mark.parametrize("bad", [{"cold_seconds": 60.01}, {"peak_memory_bytes": 2_000_000_001}, {"swap_after_bytes": 6}, {"jobs_undisturbed": False}])
def test_one_broken_limit_fails_even_when_others_are_missing(bad):
    assert scores.hardware({**GOOD, **bad}) == "FAIL"
    assert scores.hardware({**dict.fromkeys(GOOD), **({"swap_before_bytes": 5} if "swap_after_bytes" in bad else {}), **bad}) == "FAIL"


SMALL = {"cold_seconds": 1, "peak_memory_bytes": 42, "swap_before_bytes": 0, "swap_after_bytes": 0, "jobs_undisturbed": True}
NO_NUMBER = [math.nan, math.inf, -math.inf, -1, True, False, "1", "", [], [1], {}]


@pytest.mark.parametrize("name, wrong", [
    *(("cold_seconds", v) for v in [*NO_NUMBER, 0, 0.0]), *(("peak_memory_bytes", v) for v in [*NO_NUMBER, 0, 42.0, 41.5]),
    *((name, v) for name in ("swap_before_bytes", "swap_after_bytes") for v in [*NO_NUMBER, 0.0, 0.5]),
    *(("jobs_undisturbed", v) for v in ("false", "true", "", 0, 1, 1.0, [], [True], math.nan))])
def test_what_is_no_measurement_is_never_a_pass_or_a_fail(name, wrong):
    assert scores.hardware(SMALL) == "PASS"
    assert scores.hardware({**SMALL, name: wrong}) == "NOT MEASURABLE"


@pytest.mark.parametrize("name", list(SMALL))
def test_no_wrong_value_hides_a_limit_that_is_really_broken(name):
    """As with a missing figure: what was measured and lies over its limit fails."""
    over = {"cold_seconds": 61} if name != "cold_seconds" else {"peak_memory_bytes": 2_000_000_001}
    assert scores.hardware({**SMALL, **over, name: "x"}) == "FAIL"


@pytest.mark.parametrize("measured", [[], "PASS", 1, True, {**SMALL, "swap_before_bytes": -5, "swap_after_bytes": 3}])
def test_other_things_than_measurements(measured):
    assert scores.hardware(measured) == "NOT MEASURABLE"


def test_very_large_whole_numbers_are_numbers():
    assert scores.hardware({**SMALL, "cold_seconds": 10 ** 400}) == scores.hardware({**SMALL, "peak_memory_bytes": 10 ** 400}) == "FAIL"


def test_less_swap_afterwards_is_no_growth():
    assert scores.hardware({**GOOD, "swap_after_bytes": 0}) == "PASS"


@pytest.mark.parametrize("history, ranking, quality, machine, expected", [
    ("PASS", "PASS", "PASS", "PASS", "PASS"), ("PASS", "PASS", "PASS", "FAIL", "FAIL"), ("PASS", "PASS", "FAIL", "PASS", "FAIL"),
    ("PASS", "PASS", "FAIL", "NOT MEASURABLE", "FAIL"), ("PASS", "PASS", "PASS", "NOT MEASURABLE", "NOT MEASURABLE"), ("PASS", "PASS", "PASS", "NOT RUN", "NOT MEASURABLE"),
    ("NOT RUN", "PASS", "PASS", "PASS", "NOT MEASURABLE"), ("PASS", "NOT MEASURABLE", "NOT RUN", "PASS", "NOT MEASURABLE"), ("PASS", "NOT RUN", "NOT RUN", "NOT RUN", "NOT RUN")])
def test_only_a_model_with_every_part_passed_is_eligible(history, ranking, quality, machine, expected):
    assert scores.eligible(False, history, ranking, quality, machine) == expected


def test_synthetic_scores_are_never_eligible():
    states = ("PASS", "FAIL", "NOT MEASURABLE", "NOT RUN")
    assert not {"PASS", "FAIL"} & {scores.eligible(True, *parts) for parts in itertools.product(states, repeat=4)}


def test_package_2_gives_what_it_gave_before_it_could_take_more_names():
    """The checksum was made with the code of f9635fe, before `measure` got its last argument."""
    import hashlib
    import json
    import random
    r = random.Random(7)
    lists = [r.sample(range(1, 300), r.randint(5, 90)) for _ in range(10)]
    met = replay.in_order_met(lists)
    days = {n: f"2026-12-{1 + n % 28:02d}" for n in met}
    rel = {n: n % 3 == 0 for n in sorted(met) if n % 5 < 2}
    known = inputs.Marks("q", "2026-11-01", "2026-12-30", {}, {n for n in rel if n % 2}, rel, 0, 0, 3)
    found = {"A": replay.in_turn(lists, 999), "B": orders.best_first(orders.rrf(lists[::2] + lists), days),
             "C": orders.order("C", lists, days, None, None), "D": orders.order("D", lists, days, None, None)}
    digest = lambda results: hashlib.sha256(json.dumps(results, sort_keys=True).encode()).hexdigest()                  # noqa: E731
    assert digest(orders.measure(found, met, known, 100)) == "32022274ae8218aeda160c3e9b9ea800bfac67b2bef622356998b074c080cc4b"
    with_models = orders.measure({**found, "E": found["C"], "F": found["B"]}, met, known, 100, command.NAMES)
    assert digest({**with_models, "methods": {m: with_models["methods"][m] for m in "ABCD"}}) == digest(orders.measure(found, met, known, 100))
