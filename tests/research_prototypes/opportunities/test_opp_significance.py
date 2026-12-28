from datetime import timedelta

import pytest

from research_prototypes.opportunities import report, significance as sig, world
from research_prototypes.opportunities.world import View, claim_status


def seen(*items):
    return [{**e, "status": claim_status(e)} for e in items]


def test_a_happened_fact_beats_a_decision_which_beats_a_forecast(make_evidence):
    fact = make_evidence("f", "d")
    decided = make_evidence("p", "d", state="planned")
    forecast = make_evidence("x", "d", attribution="forecast", state="forecast")
    assert sig.drivers(seen(fact, decided, forecast))[1] == "confirmed"
    assert sig.drivers(seen(decided, forecast))[1] == "announced"
    assert sig.drivers(seen(forecast))[1] == "forecast"


def test_a_plan_told_by_a_secondary_source_is_not_an_announcement(make_evidence):
    assert sig.changed(seen(make_evidence("p", "d", state="planned", cls="secondary"))).value == "no"


def test_an_allegation_changes_nothing(make_evidence):
    answer = sig.changed(seen(make_evidence("a", "d", attribution="allegation")))
    assert (answer.value, answer.data["statuses"]) == ("no", ["allegation"])


def test_materiality_is_a_division_of_two_sourced_figures(make_evidence, rules):
    items = seen(make_evidence("m", "d", figures=[("market_volume", 1000, "kt")]),
                 make_evidence("a", "d", figures=[("affected_volume", 30, "kt")]))
    answer, share = sig.material(items, rules)
    assert (answer.value, share) == ("yes", 0.03)


def test_missing_or_incomparable_figures_are_unknown_never_zero(make_evidence, rules):
    only = seen(make_evidence("a", "d", figures=[("affected_volume", 30, "kt")]))
    assert sig.material(only, rules)[0].code == "no_market_volume"
    mixed = seen(make_evidence("m", "d", figures=[("market_volume", 1000, "mt")]), *only)
    answer, share = sig.material(mixed, rules)
    assert (answer.value, answer.code, share) == ("unknown", "units_differ", None)


def test_duration_needs_a_source_and_keeps_its_status(make_evidence, rules):
    assert sig.duration(seen(make_evidence("a", "d")), rules).value == "unknown"
    forecast = make_evidence("x", "d", attribution="forecast", state="forecast", figures=[("duration_months", 30, "months")])
    answer = sig.duration(seen(forecast), rules)
    assert (answer.value, answer.data["status"]) == ("structural", "forecast")


def test_an_expectation_published_after_the_event_is_no_baseline(make_evidence):
    event = make_evidence("e", "d", when="2030-03-01")
    late = make_evidence("b", "d", when="2030-03-02", attribution="forecast", state="forecast", effect=None, role="baseline",
                         expects_change=False)
    assert sig.expectation(seen(event, late)).value == "unknown"
    assert sig.expectation(seen(event, {**late, "published_at": "2030-02-01"})).value == "not_expected"


def test_supply_and_demand_pressure_are_never_netted(make_evidence):
    items = seen(make_evidence("s", "d", effect="supply_down"), make_evidence("t", "d", effect="demand_down"))
    assert sig.pressures(items) == {"demand": "negative", "supply": "positive"}


def test_the_price_clock_starts_at_the_event_not_at_background_figures(data, run, by_id):
    copper = by_id(run())["copper-mine-halt"]["answers"]["priced_in"]
    assert copper.data["since"] == "2030-03-04"           # the market-size figure is from January
    assert copper.data["symbol"] != "SYN.CUA"             # the hit company's own fall is not the opportunity


def test_no_price_history_is_unknown(data, rules, make_evidence):
    answer = sig.priced_in(View(data, "2030-03-10"), seen(make_evidence("e", "d")), [("NOPE", "SYN.MKT")], rules)
    assert (answer.value, answer.code, answer.data["missing"]) == ("unknown", "stale_or_missing_price", ["NOPE"])


AS_OF, SINCE = "2030-03-10", "2030-03-01"
FLAT = [["2030-02-28", 100.0], ["2030-03-08", 100.0]]
BAD = {"missing": [],
       "one_close_years_ago": [["2025-01-01", 100.0]],
       "stale_start": [["2029-12-01", 100.0], ["2030-03-08", 100.0]],
       "stale_end": [["2030-02-28", 100.0], ["2030-03-02", 100.0]],         # checked at a later day below
       "nothing_since_the_report": [["2030-02-28", 100.0]],
       "nothing_before_the_report": [["2030-03-08", 100.0]]}


def priced(data, rules, make_evidence, pairs, as_of=AS_OF):
    return sig.priced_in(View(data, as_of), seen(make_evidence("e", "d", when=SINCE)), pairs, rules)


@pytest.mark.parametrize("side", ["asset", "benchmark"])
@pytest.mark.parametrize("case", [c for c in BAD if c != "stale_end"])
def test_a_missing_or_stale_price_is_unknown_on_either_side(data, rules, make_evidence, side, case):
    data.prices.update({"A": FLAT, "B": FLAT, ("A" if side == "asset" else "B"): BAD[case]})
    answer = priced(data, rules, make_evidence, [("A", "B")])
    assert (answer.value, answer.code) == ("unknown", "stale_or_missing_price")
    assert View(data, AS_OF).move("A" if side == "asset" else "B", SINCE, rules["max_price_gap_days"]) is None


@pytest.mark.parametrize("side", ["asset", "benchmark"])
def test_a_stale_last_close_is_unknown_on_either_side(data, rules, make_evidence, side):
    later = [["2030-02-28", 100.0], ["2030-05-01", 100.0]]
    data.prices.update({"A": later, "B": later, ("A" if side == "asset" else "B"): BAD["stale_end"]})
    assert priced(data, rules, make_evidence, [("A", "B")], as_of="2030-05-03").value == "unknown"
    data.prices.update({"A": later, "B": later})
    assert priced(data, rules, make_evidence, [("A", "B")], as_of="2030-05-03").value == "little_move"


@pytest.mark.parametrize("end", ["start", "end"])
def test_the_price_freshness_limit_is_exact(data, rules, end):
    gap = rules["max_price_gap_days"]
    since, as_of = world.day("2030-03-01"), world.day("2030-05-01")
    for age, expected in ((gap, 0.10), (gap + 1, None)):
        first = since - timedelta(days=age if end == "start" else 1)
        last = as_of - timedelta(days=age if end == "end" else 1)
        data.prices["A"] = [[first.isoformat(), 100.0], [last.isoformat(), 110.0]]
        move = View(data, as_of.isoformat()).move("A", since.isoformat(), gap)
        assert move == (None if expected is None else pytest.approx(expected))


@pytest.mark.parametrize("move, expected", [(100.0, "unknown"), (108.0, "unknown"), (130.0, "large_move")])
def test_one_unseen_series_leaves_only_a_large_move_standing(data, rules, make_evidence, move, expected):
    data.prices.update({"A": [["2030-02-28", 100.0], ["2030-03-08", move]], "B": FLAT, "C": []})
    answer = priced(data, rules, make_evidence, [("A", "B"), ("C", "B")])
    assert (answer.value, answer.data["missing"]) == (expected, ["C"])


def test_a_development_without_a_traded_asset_is_not_called_unmoved(run, by_id):
    week = run()
    demand = by_id(week)["ai-infrastructure"]["answers"]["priced_in"]
    assert (demand.value, demand.data["missing"]) == ("unknown", ["asset"])
    text = report.development_report(week, "ai-infrastructure")
    assert "olayın kendi varlığı (işlem gören fiyatı yok)" in text and "Hareket yok demek değildir" in text


def test_a_thesis_without_a_complete_break_condition_is_not_testable():
    assert sig.testable({}).value == "no"
    assert sig.testable({"invalidation": [{"metric": "m", "op": ">", "threshold": 0, "by": ""}]}).value == "no"
    assert sig.testable({"invalidation": [{"metric": "m", "op": ">", "threshold": 0, "by": "2030-06-30"}]}).value == "yes"
