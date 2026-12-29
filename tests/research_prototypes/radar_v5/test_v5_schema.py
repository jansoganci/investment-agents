import json

import pytest

from research_prototypes.radar_v5 import check, metrics, request, schema
from .conftest import answer_of, response_of


def test_twenty_fields_and_a_form_strict_mode_accepts():
    assert len(schema.FIELDS) == 20 and "metric" in schema.FIELDS
    assert schema.strict_problem(schema.ANSWER) is None
    assert schema.STATUS == ("happened", "planned", "proposed", "forecast", "claimed", "opinion", "unclear")


def test_a_record_may_be_empty_but_not_incomplete():
    assert schema.problem(schema.blank(), schema.RECORD) is None
    assert sum(v in (None, []) for v in schema.blank().values()) == 20 - len(schema.ALWAYS)
    short = schema.blank()
    del short["facility"]
    assert "facility" in schema.problem(short, schema.RECORD)
    assert schema.problem(schema.blank(status="target"), schema.RECORD) and schema.problem(schema.blank(event="1"), schema.RECORD)


def test_every_measure_belongs_to_a_category_and_can_be_declined():
    assert all(set(m.categories) <= set(schema.CATEGORY) for m in metrics.METRICS.values())
    for value in ("other", None):
        assert schema.problem(schema.blank(metric=value), schema.RECORD) is None and metrics.fits(value, "price")
    assert not metrics.fits("revenue", "price")
    assert {"export_volume", "export_revenue", "net_income", "gross_profit", "revenue", "selling_price", "purchase_price", "price_premium",
            "stock_level", "stock_draw", "target_price"} <= set(metrics.METRICS)


@pytest.mark.parametrize("metric, words, other", [
    ("revenue", "Şirketin kârı yüzde 8 arttı", "profit"),
    ("revenue", "Profit rose 8%", "profit"),
    ("net_income", "Şirketin brüt kârı arttı", "gross_profit"),
    ("selling_price", "Hurda alım fiyatlarını düşürdü", "purchase_price"),
    ("export_volume", "İhracat gelirleri arttı", "export_revenue"),
    ("import_value", "Import volume rose", "import_volume"),
])
def test_a_measure_the_evidence_contradicts_is_found(metric, words, other):
    assert metrics.contradicted(metric, words) == other


@pytest.mark.parametrize("metric, words", [
    ("revenue", "Ciro arttı, kâr düştü"), ("profit", "Net kâr arttı"), ("export_volume", "İhracat 5 bin tona çıktı"),
    ("net_income", "Karar açıklandı"), ("revenue", "Karar ve kargo haberleri"), (None, "Kâr arttı"), ("other", "Kâr arttı"), ("stock_draw", "Kâr arttı"),
])
def test_words_that_do_not_contradict_say_nothing(metric, words):
    assert metrics.contradicted(metric, words) is None


@pytest.mark.parametrize("per_call, calls", [(1, 5), (5, 1), (2, 3)])
def test_one_and_five_posts_a_call_use_the_same_question(posts, per_call, calls):
    sent = [request.body(some) for some in request.batches(list(posts.values()), per_call)]
    assert len(sent) == calls
    for body in sent:
        assert body["thinking"] == {"type": "disabled"} and body["tools"][0]["function"]["strict"] is True
        assert body["tool_choice"]["function"]["name"] == body["tools"][0]["function"]["name"]
        assert body["tools"][0]["function"]["parameters"] is schema.ANSWER and body["messages"][0]["content"] == request.SYSTEM
        json.dumps(body)
    assert [a["article"] for b in sent for a in json.loads(b["messages"][1]["content"])["articles"]] == [1, 2, 3, 4, 5]
    assert all(name in request.SYSTEM for name in metrics.METRICS)


def test_one_broken_post_does_not_cost_the_others(perfect):
    bad = {**perfect, 2: [{**perfect[2][0], "status": "done"}]}
    del bad[3]
    got = request.read(response_of({**bad, 99: []}), [1, 2, 3, 4, 5])
    assert set(got.records) == {1, 4, 5} and set(got.broken) == {2, 3} and got.strangers == 1
    assert "done" in got.broken[2] and got.broken[3] == "no answer for this post"


@pytest.mark.parametrize("response, why", [
    ({}, "tool"), (response_of({}, finish="length"), "cut"),
    ({"choices": [{"message": {"content": "{}"}}]}, "tool"),
    ({"choices": [{"message": {"tool_calls": [{"function": {"name": request.TOOL, "arguments": "{"}}]}}]}, "JSON"),
    ({"choices": [{"message": {"tool_calls": [{"function": {"name": request.TOOL, "arguments": "[]"}}]}}]}, "form"),
    ({"choices": [{"message": {"tool_calls": [{"function": {"name": request.TOOL, "arguments": '{"articles": [{"article": [1]}, 5]}'}}]}}]}, "no answer"),
])
def test_an_unreadable_answer_gives_a_reason(response, why):
    got = request.read(response, [1, 2])
    assert not got.records and all(why in reason for reason in got.broken.values()) and set(got.broken) == {1, 2}


def test_the_code_checks_never_complain_about_an_empty_field(posts):
    lone = schema.blank(category="production", movement="stops", evidence=[posts[1]["text"]])
    assert check.findings(lone, posts[1]) == []


def test_the_code_checks_find_what_the_post_does_not_have(posts, labels):
    good = {**answer_of(labels[2][0]), "stated_cause": "sızıntının ardından", "commodities": [{"name": "copper", "product": None, "mention": "Bakır"}]}
    assert check.findings(good, posts[2]) == []
    for change, word in [({"evidence": ["uydurma cümle"]}, "evidence"), ({"companies": [{"name": "X", "mention": "Yok AŞ"}]}, "companies"),
                         ({"numbers": [{**good["numbers"][0], "value": "130 bin"}]}, "numbers"), ({"places": ["Peru"]}, "places"),
                         ({"end_date": "15 Ocak"}, "end_date"), ({"metric": "revenue"}, "metric"),
                         ({"commodities": [{"name": "nickel", "product": None, "mention": "Bakır"}]}, "commodities")]:
        assert any(f.startswith(word) for f in check.findings({**good, **change}, posts[2])), change


def test_a_number_says_how_exact_it_is():
    number = {"value": "38", "unit": "yüzde", "currency": None, "qualifier": "greater_than", "means": "change", "period": None}
    assert schema.QUALIFIER == ("exact", "about", "greater_than", "less_than", "at_least", "at_most") and "probability" in schema.MEANS
    assert schema.problem(schema.blank(numbers=[number]), schema.RECORD) is None
    for bad in ({**number, "qualifier": None}, {**number, "qualifier": "over"}, {k: v for k, v in number.items() if k != "qualifier"}):
        assert "qualifier" in schema.problem(schema.blank(numbers=[bad]), schema.RECORD)
    assert all(name in request.SYSTEM for name in (*schema.QUALIFIER, *schema.MEANS))


def test_an_answer_of_the_first_trial_can_still_be_read(perfect):
    old = [{**perfect[4][0], "numbers": [{k: v for k, v in n.items() if k != "qualifier"} for n in perfect[4][0]["numbers"]]}]
    got = request.read(response_of({4: old}), [4], form=1)
    assert got.records[4][0]["numbers"][0]["qualifier"] is None                                 # unknown, not "exact"
    assert "qualifier" in request.read(response_of({4: old}), [4]).broken[4]                    # today it is asked for
    assert request.read(response_of({4: [{**old[0], "status": "done"}]}), [4], form=1).broken   # nothing else is forgiven
    assert request.read(response_of({4: perfect[4]}), [4], form=1).records[4] == perfect[4]
