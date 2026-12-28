from research_prototypes.opportunities import significance as sig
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
    assert (answer.value, answer.code) == ("unknown", "no_price_history")


def test_a_thesis_without_a_complete_break_condition_is_not_testable():
    assert sig.testable({}).value == "no"
    assert sig.testable({"invalidation": [{"metric": "m", "op": ">", "threshold": 0, "by": ""}]}).value == "no"
    assert sig.testable({"invalidation": [{"metric": "m", "op": ">", "threshold": 0, "by": "2030-06-30"}]}).value == "yes"
