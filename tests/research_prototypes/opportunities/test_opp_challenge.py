import pytest

from research_prototypes.opportunities import challenge
from research_prototypes.opportunities.challenge import invalidation_state
from research_prototypes.opportunities.world import View

CONDITION = {"metric": "m", "op": ">", "threshold": 1, "by": "2030-06-30"}


def seen(day, value):
    return {"metric": "m", "date": day, "value": value, "published_at": day}


def test_silence_is_not_proof():
    assert invalidation_state(CONDITION, [], "2030-07-15", 45) == "no_data"
    assert invalidation_state(CONDITION, [seen("2030-03-01", 0)], "2030-07-15", 45) == "no_data"
    assert invalidation_state(CONDITION, [seen("2030-06-20", 0)], "2030-07-15", 45) == "expired"
    assert invalidation_state(CONDITION, [seen("2030-03-01", 0)], "2030-03-15", 45) == "holding"
    assert invalidation_state(CONDITION, [seen("2030-03-01", 2)], "2030-03-15", 45) == "triggered"
    assert invalidation_state(CONDITION, [seen("2030-08-01", 2)], "2030-09-01", 45) == "no_data"   # after the deadline


def test_a_met_condition_breaks_the_thesis_and_archives(data, run, by_id):
    data.observations.append({"metric": "cu_mine_restarted", "date": "2030-03-09", "value": 1, "published_at": "2030-03-09"})
    copper = by_id(run())["copper-mine-halt"]
    assert (copper["challenge"]["verdict"], copper["bucket"]) == ("broken", "archive")


def test_counter_evidence_weakens_and_is_listed(run, by_id):
    challenge = by_id(run())["copper-mine-halt"]["challenge"]
    assert challenge["verdict"] == "weakened" and [e["id"] for e in challenge["against"]] == ["cu-stocks"]


def test_a_move_the_whole_basket_made_is_an_alternative_explanation(data, run, by_id):
    data.prices["SYN.BASKET"] = [[d, c if d < "2030-03-08" else 107.0] for d, c in data.prices["SYN.BASKET"]]
    aluminium = by_id(run())["aluminium-curtailment"]["challenge"]
    states = {a["key"]: a["state"] for a in aluminium["alternatives"]}
    assert states["broad_market"] == "plausible" and aluminium["verdict"] == "weakened"


def test_without_the_core_figure_a_thesis_is_untested(run, by_id):
    assert by_id(run())["rare-earth-licences"]["challenge"]["verdict"] == "untested"


@pytest.mark.parametrize("stale", ["asset", "basket"])
def test_a_stale_price_leaves_the_general_rally_unchecked(data, rules, make_evidence, stale):
    fresh, old = [["2030-02-28", 100.0], ["2030-03-08", 110.0]], [["2025-01-01", 100.0], ["2030-03-08", 110.0]]
    data.prices.update({"A": old if stale == "asset" else fresh, data.basket: old if stale == "basket" else fresh})
    items = [{**make_evidence("e", "d"), "status": "confirmed"}]
    rally = next(a for a in challenge.alternatives(View(data, "2030-03-10"), ["supply"], items, "A", rules)
                 if a["needs"] == "basket")
    assert rally["state"] == "unchecked" and "measured" not in rally
