"""The four orders, on lists small enough to check by hand and on made-up posts through the whole command. The record and the marks come from
the same real code as in the tests of package 1. No real post, no model, no network."""

import itertools
import json
from fractions import Fraction
from functools import reduce
from operator import add

import pytest

from research_prototypes.agent5_order import command, orders
from research_prototypes.agent5_replay import inputs, replay
from research_prototypes.radar_search import trial
from shared import config
from tests.interpretation.test_interpretation import plan
from tests.research_prototypes.agent5_replay.test_agent5_replay import LIMIT, SECRETS, small, world  # noqa: F401 — fixtures

SAME_DAY = dict.fromkeys(range(1, 200), "2026-12-01")


def by_rrf(lists, days=SAME_DAY):
    return orders.best_first(orders.rrf(lists), days)


def by_d(lists, days=SAME_DAY):
    return orders.order("D", lists, days, None, None)


def marks(related, unrelated=(), before=()):
    return inputs.Marks("q", "2026-11-01", "2026-12-30", {}, set(before), {**dict.fromkeys(related, True), **dict.fromkeys(unrelated, False)}, 0, 0, 0)


def measured(lists, known, limit, **changed):
    """The real orders A, C and D; B, which needs an archive, stands in as C unless a test gives it."""
    met = replay.in_order_met(lists)
    found = {"A": replay.in_turn(lists, 999), "B": by_rrf(lists), "C": by_rrf(lists), "D": by_d(lists), **changed}
    return orders.measure(found, met, known, limit)


# --- reciprocal rank fusion

def test_rrf_adds_one_over_sixty_plus_rank_and_nothing_for_a_search_that_lacks_the_post():
    scores = orders.rrf([[1, 2, 3], [3, 1], [4]])
    assert scores == {1: Fraction(1, 61) + Fraction(1, 62), 2: Fraction(1, 62), 3: Fraction(1, 63) + Fraction(1, 61), 4: Fraction(1, 61)}
    assert by_rrf([[1, 2, 3], [3, 1], [4]]) == [1, 3, 4, 2]


def test_lists_of_unequal_length_an_empty_one_and_repeats_across_searches():
    lists = [[1], [], [5, 1, 6, 7, 8, 9], [9]]
    assert sorted(by_rrf(lists)) == sorted(by_d(lists)) == [1, 5, 6, 7, 8, 9]                  # each post once
    assert by_rrf(lists)[0] == 1 and by_rrf([]) == by_d([]) == []


def test_the_risk_the_roadmap_names_is_real():
    """First in one search is less than place 61 in two."""
    lists = [[1], [*range(101, 161), 2], [*range(101, 161), 2]]
    scores = orders.rrf(lists)
    assert scores[1] == Fraction(1, 61) < scores[2] == Fraction(2, 121) and by_rrf(lists)[-1] == 1


def test_equal_scores_are_ordered_as_find_orders_them():
    days = {1: "2026-12-05", 2: "2026-12-09", 3: "2026-12-05", 4: "2026-12-01"}
    for lists in ([[1], [2], [3], [4]], [[4], [3], [2], [1]]):                                  # whatever order the searches stand in
        assert by_rrf(lists, days) == by_d(lists, days) == [2, 3, 1, 4]                         # newer day, then higher id


def test_a_tie_is_not_broken_by_rounding():
    """Two posts with the same three places, in another order of the searches: added up as floats they can differ."""
    one, two = (1, 2, 7), (2, 7, 1)
    three, four = (reduce(add, (1 / (60 + place) for place in order)) for order in ((1, 2, 7), (2, 7, 1)))
    assert three != four or len({reduce(add, (1 / (60 + x) for x in p)) for p in itertools.permutations(one)}) > 1
    fill = itertools.count(100)
    lists = [[1 if r == a else 2 if r == b else next(fill) for r in range(1, 7 + 1)] for a, b in zip(one, two)]
    scores, days = orders.rrf(lists), dict.fromkeys(range(1, 400), "2026-12-01")
    assert scores[1] == scores[2]
    found = by_rrf(lists, days)
    assert found.index(1) == found.index(2) + 1                                                  # a tie: the higher id first


# --- order D

def test_the_first_five_of_every_search_come_first_and_the_rest_by_rrf():
    lists = [[1, 2, 3, 4, 5, 6, 7], [6, 7, 11, 12, 13, 14, 8], [21]]
    assert orders.protected(lists) == {1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 21}
    found, scores = by_d(lists), orders.rrf(lists)
    assert set(found[:11]) == orders.protected(lists) and found[11:] == [14, 8]
    assert [scores[n] for n in found[:11]] == sorted((scores[n] for n in found[:11]), reverse=True)


def test_order_d_keeps_what_rrf_alone_drops():
    lists = [[1], [*range(101, 161), 2, 3], [*range(101, 161), 2, 3]]
    assert 1 not in by_rrf(lists)[:62] and 1 in by_d(lists)[:6]


# --- measuring

def test_what_is_gained_lost_and_unknown_is_counted_apart():
    lists = [[1, 2, 3, 4], [5, 2, 4, 6]]                                                         # in turn: 1 5 2 3 4 6; RRF: 2 4 5 1 3 6
    r = measured(lists, marks(related=[1, 4], unrelated=[2], before=[1]), 3)
    a, c = r["methods"]["A"], r["methods"]["C"]
    assert (a["first_posts"], c["first_posts"]) == ([1, 5, 2], [2, 4, 5])
    assert a["first"] == {"posts": 3, "related": 1, "unrelated": 1, "unknown": 1} and c["first"] == {"posts": 3, "related": 1, "unrelated": 1, "unknown": 1}
    assert (c["related_gained"], c["related_lost"], c["unknown_gained"]) == ([4], [1], 0)
    assert c["single_search"] == {"in_base": 1, "kept": 0, "lost": [1], "gained": []}
    assert r["base_losses"] == {"posts": 1, "found_by_several": 1, "found_by_one": 0}
    assert c["losses_of_base"] == {"posts": 1, "recovered": [4], "still_outside": []}
    assert c["found_by_old_search"] == {"posts": 1, "in_first": 0} and c["missed_by_old_search"] == {"posts": 1, "in_first": 1}
    assert r["candidates"] == {"posts": 6, "related": 2, "unrelated": 1, "unknown": 3}
    assert all(r["methods"]["A"][k] == [] for k in ("related_gained", "related_lost"))


def test_an_unknown_post_is_never_counted_as_unrelated_and_changes_no_verdict():
    lists = [[1, 2, 3, 4]]
    known, silent = measured(lists, marks([1], [2, 3]), 3), measured(lists, marks([1]), 3)
    assert known["methods"]["C"]["first"]["unrelated"] == 2 and silent["methods"]["C"]["first"] == {"posts": 3, "related": 1, "unrelated": 0, "unknown": 2}
    assert known["methods"]["C"]["verdict"] == silent["methods"]["C"]["verdict"] == "PASS"


def test_recall_counts_every_known_related_post_even_one_no_search_found():
    r = measured([[1, 2, 3]], marks([1, 99]), 3)
    assert r["methods"]["A"]["recall"] == {"found": 1, "of": 2, "percent": 50.0} and r["related_not_found"] == 1
    assert r["methods"]["A"]["recall_at"] == {d: {"found": 1, "of": 2, "percent": 50.0} for d in ("10", "20", "50")}


def test_the_depths_are_counted_on_the_order_itself():
    lists = [list(range(1, 61))]
    at = measured(lists, marks([1, 10, 11, 20, 21, 50, 51]), 60)["methods"]["A"]["recall_at"]
    assert {d: v["found"] for d, v in at.items()} == {"10": 2, "20": 4, "50": 6}


def test_the_target_is_44_of_48():
    assert [orders.needed(n) for n in (48, 47, 49, 12, 1)] == [44, 44, 45, 11, 1]


@pytest.mark.parametrize("inside, verdict", [(44, "PASS"), (43, "FAIL")])
def test_one_post_decides_at_the_edge_of_the_target(inside, verdict):
    """48 related; order C brings `inside` of them into the first 100, today's order none (all stand in two searches)."""
    first, rest = list(range(1, 101)), list(range(101, 200))
    related = first[:inside] + rest[:48 - inside]
    met = {n: [1, 2] for n in first + rest}
    found = {"A": rest[48:] + first[inside:] + rest[:48] + first[:inside], "C": first + rest}
    found |= {"B": found["A"], "D": found["A"]}
    r = orders.measure(found, met, marks(related), 100)
    assert r["methods"]["C"]["recall"]["found"] == inside and r["methods"]["C"]["target"]["needed"] == 44 and r["methods"]["C"]["verdict"] == verdict


def test_reaching_the_number_is_not_enough_when_a_post_of_one_search_is_lost():
    met = {1: [1], **{n: [1, 2] for n in range(2, 20)}}
    a = [1, *range(8, 20), *range(2, 8)]                                                         # 1 is in today's first 12 by one search only
    c = [*range(2, 20), 1]
    r = orders.measure({"A": a, "B": a, "C": c, "D": c}, met, marks(range(1, 13)), 12)["methods"]["C"]
    assert r["target"] == {"needed": 11, "reached": True, "single_search_kept": False} and r["verdict"] == "FAIL" and r["single_search"]["lost"] == [1]


@pytest.mark.parametrize("passing, expected", [("BCD", "B"), ("CD", "C"), ("D", "D"), ("ABCD", "A"), ("", None)])
def test_of_several_that_pass_the_simplest_is_recommended(passing, expected):
    assert orders.recommended({"methods": {m: {"verdict": "PASS" if m in passing else "FAIL"} for m in "ABCD"}}) == expected


@pytest.mark.parametrize("posts, words", [([1, 2], "1 missing, 0 more, 0 repeated"), ([1, 2, 3, 4], "0 missing, 1 more, 0 repeated"),
                                          ([1, 2, 3, 3], "0 missing, 0 more, 1 repeated"), ([1, 2, 4], "1 missing, 1 more, 0 repeated")])
def test_an_order_with_other_posts_is_not_measurable(posts, words):
    orders.same_posts("B", [3, 2, 1], [1, 2, 3])
    with pytest.raises(inputs.NotMeasurable, match=words):
        orders.same_posts("B", posts, [1, 2, 3])


# --- the whole command on made-up posts

@pytest.fixture
def go(world, capsys):  # noqa: F811
    runs = itertools.count(1)

    def _go(**changed):
        """(exit code, report or None, everything printed and written)"""
        out = world.files / f"order{next(runs)}"
        given = {"--db": world.copy, "--record": world.record, "--practice-dir": world.practice, "--out": out,
                 **{"--" + k.replace("_", "-"): v for k, v in changed.items()}}
        code = command.main([str(x) for pair in given.items() for x in pair])
        said = capsys.readouterr()
        report = json.loads((out / "report.json").read_text()) if out.is_dir() else None
        return code, report, said.out + said.err + ("".join(p.read_text() for p in sorted(out.iterdir())) if out.is_dir() else "")
    return _go


def no_comparison(answer, words):
    code, done, said = answer
    assert (code, done["verdict"], done["results"], done["recommended"], done["labels"]) == (3, "NOT MEASURABLE", None, None, None)
    assert words in done["reason"] and "No order was compared" in said


def test_the_four_orders_hold_the_same_posts_and_a_is_what_agent_5_did(world, go):  # noqa: F811
    code, done, said = go()
    r = done["results"]
    assert done["package_1"] == "PASS" and done["replay"]["result"] == "PASS" and list(r["methods"]) == ["A", "B", "C", "D"]
    assert r["methods"]["A"]["first_posts"] == list(world.made.sifted) and r["limit"] == LIMIT
    assert {m["candidates"] for m in r["methods"].values()} == {20} == {r["candidates"]["posts"]}
    archive = trial.open_copy(world.copy)
    lists = [[x["id"] for x in archive.find([s["search"]], since=world.made.since, until=world.made.until).results] for s in world.made.searches]
    days = {n: way["day"] for n, way in world.made.trail.items()}
    joined = archive.find([s["search"] for s in world.made.searches], since=world.made.since, until=world.made.until)
    assert r["methods"]["B"]["first_posts"] == [x["id"] for x in joined.results][:LIMIT] and joined.total == 20
    score = {n: sum(Fraction(1, 61 + ids.index(n)) for ids in lists if n in ids) for n in days}
    newest = sorted(days, key=lambda n: (score[n], days[n], n), reverse=True)
    assert r["methods"]["C"]["first_posts"] == newest[:LIMIT]
    keep = {n for ids in lists for n in ids[:5]}
    assert r["methods"]["D"]["first_posts"] == ([n for n in newest if n in keep] + [n for n in newest if n not in keep])[:LIMIT]
    assert code == {"PASS": 0, "FAIL": 1}[done["verdict"]] and f"{done['verdict']}\n" in said


def test_when_no_order_passes_todays_stays_and_nothing_else_starts(go):
    code, done, said = go()                                                                      # 14 related posts cannot fit into 8 places
    assert (code, done["verdict"], done["recommended"]) == (1, "FAIL", "A") and {m["verdict"] for m in done["results"]["methods"].values()} == {"FAIL"}
    assert "Today's order stays" in said and "was not started" in said


def only_related(world, posts):  # noqa: F811
    world.change(world.practice / "marks" / "china_coal.json", lambda d: [m.update(related=int(n) in posts) for n, m in d["marks"].items()])


def test_an_order_that_passes_is_a_recommendation(world, go):  # noqa: F811
    wanted = go()[1]["results"]["methods"]["C"]["first_posts"]
    only_related(world, wanted)
    code, done, said = go()
    m = done["results"]["methods"]
    assert m["A"]["verdict"] == "FAIL" and m["C"]["verdict"] == "PASS" and m["C"]["recall"]["percent"] == 100.0
    assert (code, done["verdict"]) == (0, "PASS") and done["recommended"] == next(k for k in "ABCD" if m[k]["verdict"] == "PASS")
    assert "A recommendation only: nothing was changed." in said


def test_when_todays_order_already_passes_it_is_the_one_recommended(world, go):  # noqa: F811
    only_related(world, list(world.made.sifted))
    code, done, _ = go()
    assert (code, done["verdict"], done["recommended"]) == (0, "PASS", "A")


def test_each_search_stays_whole_when_all_are_joined(world, go):  # noqa: F811
    """A search is "(this or that) and that one": read without its brackets it would find other posts."""
    world.ask(plan=plan([["kömür*", "hava*"], ["maden*"]], [["galeri*", "fiyat*"], ["sakin*", "boşaltıl*"]]))
    done = go()[1]
    assert len(world.made.searches) == 3 and done["results"]["methods"]["B"]["candidates"] == len(world.made.trail) == 20
    assert not set(world.made.trail) & set(range(21, 41))                                        # "hava" alone is not enough


def test_a_joined_search_with_other_posts_stops_everything(go, monkeypatch):
    real = orders.one_search
    for change in (lambda ids: ids[1:], lambda ids: [*ids, 40], lambda ids: [*ids, ids[0]], lambda ids: [*ids[1:], 40]):
        monkeypatch.setattr(orders, "one_search", lambda archive, record: change(real(archive, record)))         # noqa: B023
        no_comparison(go(), "order B does not hold the same candidates")


@pytest.mark.parametrize("edit, words", [
    (lambda d: d.update(matched=7), "not the recorded run"), (lambda d: d["archive"].update(posts=39), "not the recorded run"),
    (lambda d: d["calls"].pop(1), "contradicts itself"), (lambda d: d.pop("trail"), "`trail`")])
def test_without_a_passed_replay_no_order_is_even_made(world, go, monkeypatch, edit, words):  # noqa: F811
    monkeypatch.setattr(orders, "order", lambda *a: pytest.fail("an order was made"))
    world.change(world.record, edit)
    no_comparison(go(), words)


def test_damaged_marks_stop_it_too(world, go):  # noqa: F811
    world.change(world.practice / "owner.json", lambda d: d["china_coal"].pop("unsure"))
    no_comparison(go(), "owner.json")


def test_open_answers_of_the_owner_are_told_apart_from_the_verdict(world, go):  # noqa: F811
    done = go()[1]
    assert done["labels"] == {"status": "PROVISIONAL", "marked": 40, "owner_answers_open": 4} and done["verdict"] == "FAIL"
    world.change(world.practice / "owner.json", lambda d: [part.update({n: int(n) <= 12 for n in part}) for part in d["china_coal"].values()])
    assert go()[1]["labels"] == {"status": "FINAL", "marked": 40, "owner_answers_open": 0}


def test_two_runs_give_the_same_results_and_only_the_time_differs(go):
    (_, one, _), (_, two, _) = go(), go()
    assert one["reproduced"] and one["results_sha256"] == two["results_sha256"] and set(one["runtime_seconds"]) == {"open_and_search", *"ABCD", "all"}
    one.pop("runtime_seconds"), two.pop("runtime_seconds")
    assert one == two


def test_an_order_that_changes_between_two_runs_is_not_measurable(go, monkeypatch):
    real, turn = orders.one_search, itertools.count()
    monkeypatch.setattr(orders, "one_search", lambda archive, record: real(archive, record)[::1 if next(turn) % 2 else -1])
    no_comparison(go(), "another order")


def test_an_input_that_changes_meanwhile_is_not_measurable(world, go, monkeypatch):  # noqa: F811
    real = orders.measure
    monkeypatch.setattr(orders, "measure", lambda *a: (world.record.write_text(world.record.read_text() + " "), real(*a))[1])
    no_comparison(go(), "changed while it was read")


def test_nothing_private_comes_out_and_no_model_is_asked(world, go, monkeypatch):  # noqa: F811
    from shared import ai
    from shared.radar import codex
    for module, name in ((ai, "call"), (codex, "run_process")):
        monkeypatch.setattr(module, name, lambda *a, **k: pytest.fail("a model was asked"))
    for change in (lambda d: None, lambda d: d.update(matched=7)):
        world.change(world.record, change)
        said = go()[2].replace("china_coal", "")
        assert not [s for s in (*SECRETS, str(world.files), "http") if s.casefold() in said.casefold()]


def test_an_unforeseen_error_repeats_nothing(go, monkeypatch):
    def broken(*_):
        raise RuntimeError("GİZLİMETİN")
    monkeypatch.setattr(orders, "measure", broken)
    code, done, said = go()
    assert (code, done) == (3, None) and "RuntimeError" in said and "GİZLİ" not in said


def test_the_paths_of_package_1_are_refused_here_too(world, go):  # noqa: F811
    for changed in ({"db": config.db_path()}, {"out": config.ROOT / "order-out"}, {"out": world.practice}, {"record": world.files / "none.json"}):
        code, done, said = go(**changed)
        assert (code, done) == (2, None) and "Refused" in said
    assert command.main([]) == 2 and command.main(["--db", "x"]) == 2
