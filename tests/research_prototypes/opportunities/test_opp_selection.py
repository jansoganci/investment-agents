from research_prototypes.opportunities import selection, significance as sig

SIX = {"copper-mine-halt", "ai-infrastructure", "aluminium-curtailment", "rare-earth-licences", "china-steel-exports",
       "lng-outage"}


def codes(a):
    return [r["code"] for r in a["reasons"]]


def buckets(week):
    return {name: [a["id"] for a in items] for name, items in week["buckets"].items()}


def test_at_most_five_and_the_sixth_says_why(run, by_id):
    week = run()
    assert set(buckets(week)["research_now"]) == SIX - {"lng-outage"}
    assert codes(by_id(week)["lng-outage"]) == ["over_cap"]


def test_there_is_no_quota(run):
    assert buckets(run(max_research_now=0))["research_now"] == []
    assert buckets(run("2029-01-01")) == {"research_now": [], "watch": [], "archive": []}


def test_the_listed_reasons(run, by_id):
    found = by_id(run())
    assert codes(found["wheat-crop"]) == ["forecast_only"]
    assert codes(found["nickel-quota"]) == ["large_price_move"]
    assert codes(found["zinc-rumour"]) == ["no_change"]
    assert codes(found["tin-small"]) == ["not_material"]
    assert codes(found["lithium-old"]) == ["stale"]


def test_an_announcement_can_be_kept_out_by_rule(run, by_id):
    assert "announced_only" in codes(by_id(run(announced_primary_can_be_researched=False))["nickel-quota"])


def test_researched_once_then_only_new_facts_reopen(data, run, by_id, make_evidence):
    first = run()["snapshot"]
    second = run("2030-03-17", first)
    assert buckets(second)["research_now"] == ["lng-outage"]                 # the one over the cap gets its turn
    data.evidence.append(make_evidence("rumour", "copper-mine-halt", when="2030-03-20", attribution="allegation"))
    third = run("2030-03-24", second["snapshot"])
    assert buckets(third)["research_now"] == []                              # still remembered two weeks later
    assert codes(by_id(third)["copper-mine-halt"]) == ["already_researched"]
    data.evidence.append(make_evidence("news", "copper-mine-halt", when="2030-03-26"))
    fourth = run("2030-03-31", third["snapshot"])
    assert buckets(fourth)["research_now"] == ["copper-mine-halt"]
    assert by_id(fourth)["copper-mine-halt"]["novelty"] == "updated"


def test_a_review_date_does_not_slide_forward(run):
    first = run()
    due_on = {e["development"]: e["review_on"] for e in first["snapshot"]["entries"]}
    second = run("2030-03-17", first["snapshot"])
    kept = {e["development"]: e["review_on"] for e in second["snapshot"]["entries"]}
    assert kept["ai-infrastructure"] == due_on["ai-infrastructure"] == "2030-04-09"
    third = run("2030-04-14", second["snapshot"])
    assert "ai-infrastructure" in third["review_due"]


def test_the_order_is_fixed_and_a_forecast_cannot_promote(run, by_id):
    found = by_id(run())
    china, lng = found["china-steel-exports"], found["lng-outage"]
    assert china["answers"]["duration"].value == "structural" and china["answers"]["duration"].data["status"] == "forecast"
    assert selection.order(china)[1] == selection.order(lng)[1]              # ranked like a temporary one


def test_an_unknown_price_never_ranks_as_unmoved(run, by_id):
    """Otherwise equal developments: one whose price is unknown comes after a little or some move, never ahead of it."""
    base = by_id(run())["china-steel-exports"]

    def ranked(value):
        return selection.order({**base, "answers": {**base["answers"], "priced_in": sig.Answer(value, "test")}})

    assert ranked("little_move") < ranked("some_move") < ranked("unknown") < ranked("large_move")
