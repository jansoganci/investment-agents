from datetime import timedelta

import pytest

from research_prototypes.opportunities import evaluation, pipeline, world

WEEK = "2030-03-10"


def test_nothing_published_later_changes_a_decision(base_world, data):
    """The look-ahead guard: remove everything published after the day, and add wild future data; the week is identical."""
    past = pipeline.week(base_world, WEEK)["snapshot"]
    data.evidence = [e for e in data.evidence if e["published_at"] <= WEEK]
    data.facts = [f for f in data.facts if f["published_at"] <= WEEK]
    data.observations = [o for o in data.observations if o["published_at"] <= WEEK]
    data.prices = {s: [p for p in series if p[0] <= WEEK] for s, series in data.prices.items()}
    assert pipeline.week(data, WEEK)["snapshot"] == past
    data.observations.append({"metric": "cu_mine_restarted", "date": "2030-03-09", "value": 1, "published_at": "2030-04-01"})
    data.prices["SYN.HG"].append(["2030-03-15", 999.0])
    assert pipeline.week(data, WEEK)["snapshot"] == past


def test_a_link_documented_later_is_only_a_guess_before(data):
    for edge in data.edges:
        edge["known_from"] = "2031-01-01"
    week = pipeline.week(data, WEEK)
    assert week["buckets"]["research_now"] == []


@pytest.fixture(scope="module")
def snapshot(base_world):
    return pipeline.week(base_world, WEEK)["snapshot"]


@pytest.fixture(scope="module")
def rows(base_world, snapshot):
    return evaluation.evaluate(base_world, snapshot, "2032-06-30")


def row(rows, development, vehicle, months):
    return next(r for r in rows if (r["development"], r["vehicle"], r["months"]) == (development, vehicle, months))


def test_the_entry_is_the_first_close_after_the_decision(rows):
    price = row(rows, "copper-mine-halt", "SYN.CUB", 3)["price"]
    assert price["entry"] == "2030-03-15" and price["state"] == "measured" and price["exit"] <= price["target"] == "2030-06-10"
    assert price["excess"] == pytest.approx(price["return"] - price["benchmark"]) and price["max_drawdown"] <= 0


def test_an_unreached_horizon_is_not_measured(base_world, snapshot):
    early = evaluation.evaluate(base_world, snapshot, "2030-07-01")
    assert {r["price"]["state"] for r in early if r["months"] >= 6} == {"not_matured"}
    assert {r["thesis"] for r in early if r["months"] >= 6} == {"not_matured"}
    assert {r["margin"]["state"] for r in early if r["months"] >= 6} <= {"not_matured", "not_a_company"}


def test_a_series_that_stops_is_reported_not_dropped(rows):
    assert row(rows, "copper-mine-halt", "SYN.CUC", 24)["price"]["state"] == "series_stopped"


def test_a_series_that_stops_is_not_judged_and_is_counted_apart(rows):
    stopped = row(rows, "copper-mine-halt", "SYN.CUC", 24)
    assert (stopped["direction"], stopped["incomplete"]) == ("incomplete", "series_stopped")
    assert stopped["price"]["return"] is not None                           # the partial figures stay readable
    group = next(g for g in evaluation.summarize(rows) if (g["bucket"], g["months"]) == ("research_now", 24))
    assert group["incomplete"]["series_stopped"] == 1 and group["events_incomplete"] == 1
    assert group["rows"] == (group["matched"] + group["missed"] + group["neutral"] + group["not_directional"]
                             + group["not_matured"] + sum(group["incomplete"].values()))


@pytest.mark.parametrize("benchmark", [
    [["2025-01-01", 50.0]],                                                 # one close from years ago: both ends stale
    [["2029-12-01", 50.0], ["2030-06-07", 55.0]],                           # stale at the start only
    [["2030-03-11", 50.0], ["2030-04-10", 55.0]],                           # stale at the end only
])
def test_a_stale_benchmark_gives_no_excess_return(data, rules, benchmark):
    data.prices["T.STOCK"] = [["2030-03-11", 100.0], ["2030-04-10", 104.0], ["2030-05-10", 108.0], ["2030-06-07", 110.0]]
    data.prices["T.BENCH"] = benchmark
    price = evaluation.price_outcome(data, "T.STOCK", "T.BENCH", WEEK, 3, "2031-01-01", rules)
    assert price["state"] == "measured" and price["benchmark"] is None and price["excess"] is None
    assert evaluation.judge(price, {"positive"}, rules) == ("incomplete", "no_benchmark")


def test_the_benchmark_freshness_limit_is_exact(data, rules):
    data.prices["T.STOCK"] = [["2030-03-11", 100.0], ["2030-06-07", 110.0]]
    gap = rules["eval_max_price_gap_days"]
    entry = world.day("2030-03-11")
    for age, expected in ((gap, 0.10), (gap + 1, None)):
        data.prices["T.BENCH"] = [[(entry - timedelta(days=age)).isoformat(), 50.0], ["2030-06-07", 55.0]]
        base = evaluation.price_outcome(data, "T.STOCK", "T.BENCH", WEEK, 3, "2031-01-01", rules)["benchmark"]
        assert base == (None if expected is None else pytest.approx(expected))


def test_one_benchmark_close_cannot_serve_both_ends(data, rules):
    data.prices["T.STOCK"] = [["2030-03-11", 100.0], ["2030-03-20", 60.0]]   # stops nine days in
    data.prices["T.BENCH"] = [["2030-03-08", 50.0]]                         # recent enough for either end, but one close
    assert evaluation.price_outcome(data, "T.STOCK", "T.BENCH", WEEK, 3, "2031-01-01", rules)["benchmark"] is None


@pytest.mark.parametrize("direction", ["positive", "negative"])
@pytest.mark.parametrize("excess", [0.0, 1.1 - 1 - 0.1, -1e-12])
def test_no_excess_return_is_neutral_for_either_thesis(rules, direction, excess):
    assert evaluation.judge({"state": "measured", "excess": excess}, {direction}, rules) == ("neutral", None)


def test_direction_is_judged_outside_the_neutral_band(rules):
    def judged(excess, direction, band=0.0):
        return evaluation.judge({"state": "measured", "excess": excess}, {direction}, {**rules, "eval_neutral_band": band})[0]

    assert [judged(0.01, "positive"), judged(0.01, "negative")] == ["matched", "missed"]
    assert [judged(-0.01, "negative"), judged(-0.01, "positive")] == ["matched", "missed"]
    assert judged(0.01, "positive", band=0.02) == "neutral"
    assert judged(0.05, "mixed") == "not_directional"


def made(development, direction, why=None):
    return {"development": development, "bucket": "research_now", "months": 3, "direction": direction, "incomplete": why,
            "thesis": "unknown", "margin": {"state": "no_data"}}


def test_every_event_weighs_the_same_however_many_companies_it_has(rules):
    many, one = [made("many", "matched") for _ in range(9)], [made("one", "missed")]
    group, = evaluation.summarize(many + one, {**rules, "eval_min_sample": 2})
    assert (group["matched"], group["missed"], group["events_judged"]) == (9, 1, 2)
    assert group["rate"] == pytest.approx(0.5)                              # not 9 / 10


def test_an_event_without_a_judged_company_does_not_count_towards_the_sample(rules):
    rows_ = [made("a", "matched"), made("b", "neutral"), made("c", "incomplete", "no_entry_price"),
             made("d", "not_directional"), made("e", "not_matured")]
    group, = evaluation.summarize(rows_, {**rules, "eval_min_sample": 2})
    assert (group["events"], group["events_judged"], group["events_incomplete"], group["rate"]) == (5, 1, 1, None)
    assert group["incomplete"] == {"series_stopped": 0, "no_entry_price": 1, "no_benchmark": 0}


def test_thesis_margin_and_price_are_separate(rows):
    bev = row(rows, "aluminium-curtailment", "SYN.BEV", 12)
    assert bev["thesis"] == "broken"                                          # the capacity came back
    assert bev["margin"]["change_pp"] == pytest.approx(-1.5)
    assert bev["price"]["state"] == "measured"
    assert row(rows, "copper-mine-halt", "SYN.CUA", 12)["direction"] == "not_directional"   # mixed: nothing to match


def test_watched_and_archived_are_measured_too_and_small_samples_show_no_rate(rows):
    groups = evaluation.summarize(rows)
    assert {g["bucket"] for g in groups} == {"research_now", "watch", "archive"}
    assert all(g["rate"] is None and g["events_judged"] < 20 for g in groups)


def test_an_edited_snapshot_is_refused(base_world, snapshot):
    edited = {**snapshot, "entries": snapshot["entries"][1:]}
    with pytest.raises(ValueError, match="changed"):
        evaluation.evaluate(base_world, edited, "2032-06-30")
    with pytest.raises(ValueError, match="changed"):
        pipeline.week(base_world, "2030-03-17", edited)


def test_month_ends():
    add = evaluation.add_months
    assert add(world.day("2030-11-30"), 3).isoformat() == "2031-02-28"
