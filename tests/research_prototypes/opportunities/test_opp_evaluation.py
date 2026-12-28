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


def test_thesis_margin_and_price_are_separate(rows):
    bev = row(rows, "aluminium-curtailment", "SYN.BEV", 12)
    assert bev["thesis"] == "broken"                                          # the capacity came back
    assert bev["margin"]["change_pp"] == pytest.approx(-1.5)
    assert bev["price"]["state"] == "measured"
    assert row(rows, "copper-mine-halt", "SYN.CUA", 12)["direction_matched"] is None      # mixed: nothing to match


def test_watched_and_archived_are_measured_too_and_small_samples_show_no_rate(rows):
    groups = evaluation.summarize(rows)
    assert {g["bucket"] for g in groups} == {"research_now", "watch", "archive"}
    assert all(g["rate"] is None and g["developments"] < 20 for g in groups)


def test_an_edited_snapshot_is_refused(base_world, snapshot):
    edited = {**snapshot, "entries": snapshot["entries"][1:]}
    with pytest.raises(ValueError, match="changed"):
        evaluation.evaluate(base_world, edited, "2032-06-30")
    with pytest.raises(ValueError, match="changed"):
        pipeline.week(base_world, "2030-03-17", edited)


def test_month_ends():
    add = evaluation.add_months
    assert add(world.day("2030-11-30"), 3).isoformat() == "2031-02-28"
