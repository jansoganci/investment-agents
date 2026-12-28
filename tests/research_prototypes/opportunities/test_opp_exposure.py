import pytest

from research_prototypes.opportunities import exposure
from research_prototypes.opportunities.world import View, validate


def view(data, **values):
    """Facts of one company: metric=value, or metric=(value, {overrides})."""
    data.facts = []
    for metric, value in values.items():
        value, extra = value if isinstance(value, tuple) else (value, {})
        data.facts.append({"id": metric, "company": "co:cu_free", "metric": metric, "value": value, "unit": "share", "asset": None,
                           "period": "FY2029", "scope": "consolidated", "source": "test", "published_at": "2030-02-01", **extra})
    return View(data, "2030-03-10")


def assess(v, role, direction, rules):
    return exposure.assess(v, "co:cu_free", role, "commodity:copper", direction, rules)


def test_without_revenue_exposure_there_is_no_number(data, rules):
    out = assess(view(data, ebit_margin=0.2), "producer", "positive", rules)
    assert out.estimates == [] and out.refused == ["revenue_exposure_unknown"]
    assert ("revenue exposure", "revenue_share") in out.missing


def test_producer_arithmetic_and_hedge_caveat(data, rules):
    out = assess(view(data, revenue_share=0.5, ebit_margin=0.2), "producer", "positive", rules)
    revenue, margin = out.estimates
    assert revenue["value"] == pytest.approx(0.05) and "before_hedging" in revenue["caveats"]
    assert margin["value"] == pytest.approx((0.25 / 1.05 - 0.2) * 100)
    hedged = assess(view(data, revenue_share=0.5, hedged_share=0.4), "producer", "negative", rules)
    assert hedged.estimates[0]["value"] == pytest.approx(-0.03) and "before_hedging" not in hedged.estimates[0]["caveats"]


def test_consumer_hedge_and_pass_through(data, rules):
    gross = assess(view(data, input_cost_share=0.2, cogs_to_revenue=0.5), "consumer", "negative", rules).estimates[0]
    assert gross["value"] == pytest.approx(-1.0) and "before_pass_through" in gross["caveats"]
    net = assess(view(data, input_cost_share=0.2, cogs_to_revenue=0.5, hedged_share=0.5, pass_through=0.8),
                 "consumer", "negative", rules).estimates[0]
    assert net["value"] == pytest.approx(-0.1) and net["caveats"] == ["scenario", "volumes_held"]


def test_stock_on_hand_delays_but_does_not_shrink_the_effect(data, rules):
    base = dict(input_cost_share=0.2, cogs_to_revenue=0.5)
    now = assess(view(data, **base), "consumer", "negative", rules).estimates[0]
    later = assess(view(data, **base, inventory_months=3), "consumer", "negative", rules).estimates[0]
    assert later["value"] == now["value"] and (now["lag_months"], later["lag_months"]) == (None, 3)


@pytest.mark.parametrize("extra", [{"scope": "segment A"}, {"period": "FY2030", "published_at": "2030-03-01"}])
def test_figures_of_another_scope_or_period_are_not_combined(data, rules, extra):
    out = assess(view(data, revenue_share=0.5, hedged_share=(0.4, extra)), "producer", "positive", rules)
    assert out.estimates == [] and out.refused == ["scope_or_period_mismatch"]


def test_a_figure_about_another_asset_is_not_used(data, rules):
    out = assess(view(data, revenue_share=(0.5, {"asset": "commodity:aluminium"})), "producer", "positive", rules)
    assert out.refused == ["revenue_exposure_unknown"]


def test_a_mixed_direction_gets_no_number(data, rules):
    assert assess(view(data, revenue_share=0.5), "producer", "mixed", rules).refused == ["mixed_direction"]


def test_an_impossible_share_stops_the_load(data):
    view(data, revenue_share=1.4)
    with pytest.raises(ValueError, match="between 0 and 1"):
        validate(data)
