"""Mixed-unit SEC regression. Synthetic statements, including a non-additive quarterly average."""
import pytest

from agents.analysis.ai import figure_items
from agents.analysis.measures import analyse
from shared.export import company
from shared.sec.facts import Facts

SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"


def statements(scale=1000000):
    tags = {}

    def add(tag, unit, start, end, value, form):
        rows = tags.setdefault(tag, {"units": {unit: []}})["units"][unit]
        rows.append(dict(start=start, end=end, val=value, form=form, filed=end, accn="report-" + end))

    for year, count in enumerate([750100000, 751800000, 740000000, 735000000, 730000000, 720000000, 708300000], 2020):
        q = year == 2026
        end = str(year) + ("-09-30" if q else "-12-31")
        start = str(year) + ("-07-01" if q else "-01-01")
        form = "10-Q" if q else "10-K"
        add("Revenues", "USD", f"{year}-01-01", end, 20000000000, form)
        add(SHARES, "shares", start, end, count / scale if year > 2020 else count, form)
        add("NetIncomeLoss", "USD", start, end, count * 3.001, form)
        add("EarningsPerShareDiluted", "USD/shares", start, end, 3, form)
    return {"facts": {"us-gaap": tags}}


@pytest.mark.parametrize("scale", [1, 1000, 1000000])
def test_reported_precision_and_quarter_survive_normalization(scale):
    raw = statements(scale)
    facts = Facts(raw)
    result = analyse(facts, "TEST")
    assert result.last == "2026-09-30"
    assert result.measures["share_count"]["value"] == pytest.approx(708.3 / 750.1 - 1)
    assert result.series["shares"][result.last] == 708300000
    assert result.figures["shares"][result.last].value == 708300000
    assert raw["facts"]["us-gaap"][SHARES]["units"]["shares"][-1]["val"] == 708300000 / scale
    item = next(i for i in figure_items(result) if i["id"] == "shares")
    assert "708,300,000 shares" in item["claim"] and "USD" not in item["claim"]
    assert "2026-07-01" in item["claim"] and item["values"] == [708300000]
    assert bool(facts.share_scales) == (scale != 1)


@pytest.mark.parametrize("problem", ["period", "filing", "conflict", "no_eps", "zero", "reverse"])
def test_unresolved_discontinuity_cannot_be_rewarded_or_audited_as_a_known_count(problem):
    raw = statements()
    tags = raw["facts"]["us-gaap"]
    eps = tags["EarningsPerShareDiluted"]["units"]["USD/shares"]
    if problem == "period":
        eps[-1]["start"] = "2026-01-01"
    if problem == "filing":
        eps[-1]["accn"] = "other"
    if problem == "conflict":
        eps.append(dict(eps[-1], val=1.23))
    if problem == "no_eps":
        eps.clear()
    if problem == "zero":
        tags[SHARES]["units"]["shares"][-1]["val"] = 0
    if problem == "reverse":
        eps.clear()
        tags[SHARES]["units"]["shares"][0]["val"] = .00075
    r = analyse(Facts(raw), "TEST")
    assert r.measures["share_count"]["value"] is r.measures["share_count"]["mark"] is None
    assert r.series["shares"] == r.figures["shares"] == {}
    assert any(f["flag"] == "data_check" and "share" in f["detail"] for f in r.flags)
    assert not any(i["id"] == "shares" for i in figure_items(r))


def test_legacy_bad_share_mark_is_suppressed_without_overwriting_history():
    source = {"value": -1.0, "mark": "good", "decisive": "no"}
    f = company.project({"measures": {"share_count": source}}, None, False, set())
    assert f["metrics"]["share_count"] == {"value": None, "mark": None, "decisive": False}
    assert source["value"] == -1.0 and source["mark"] == "good"
