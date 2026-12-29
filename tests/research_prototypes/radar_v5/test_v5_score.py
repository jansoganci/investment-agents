"""The measuring rules. The first part is the owner's rule: an empty field is not a failure and not a success."""

import copy
import itertools

import pytest

from research_prototypes.radar_v5 import schema, score

SENTENCE = "Kurgu Bakır ve Deneme Maden, Şili'de Londra fiyatına göre bakır üretimini grev yüzünden 5 bin ton azalttı."
POST = {1: {"id": 1, "title": "Üretim azaldı", "text": SENTENCE}}
# ten facts: category, metric, movement, status, copper, two companies, Chile, the market and the cause
TEN = {"category": "production", "metric": "production_volume", "movement": "falls", "status": "happened", "commodities": [{"name": "copper"}],
       "companies": [{"name": "Kurgu Bakır"}, {"name": "Deneme Maden"}], "places": ["Chile"], "market": "Londra", "stated_cause": "grev", "evidence": [SENTENCE]}


def record(**changes):
    full = {**TEN, **changes}
    full["commodities"] = [{"product": None, "mention": "bakır", **c} for c in full["commodities"]]
    full["companies"] = [{"mention": c["name"], **c} for c in full["companies"]]
    return schema.blank(what="copper output", **full)


def result(*records, label=None):
    return score.score(POST, {1: [label or TEN]}, {1: list(records)})


def content(*records, label=None):
    return result(*records, label=label)["content"]


def test_ten_facts_all_recorded_is_100_percent_although_many_fields_stay_empty():
    got = content(record())
    assert (got["in_posts"], got["correct"], got["precision"], got["recall"]) == (10, 10, 1.0, 1.0)
    empty = [f for f, v in record().items() if v in (None, [])]
    assert len(empty) == 8                                 # the empty fields were there, and cost nothing


def test_a_short_post_with_every_fact_recorded_is_100_percent():
    label = {"category": "production", "movement": "falls", "status": "happened", "commodities": [{"name": "copper"}], "evidence": [SENTENCE]}
    only = record(metric=None, companies=[], places=[], market=None, stated_cause=None)
    got = content(only, label=label)
    assert (got["in_posts"], got["precision"], got["recall"], got["invented"]) == (4, 1.0, 1.0, 0)


@pytest.mark.parametrize("changes, precision, recall", [
    ({}, 1.0, 1.0),                                                                             # 10 right
    ({"market": None, "stated_cause": None}, 1.0, 0.8),                                         # 8 right, 2 left out
    ({"facility": "Örnek", "sector": "mining"}, 10 / 12, 1.0),                                  # 10 right, 2 invented
    ({"market": "Şanghay", "stated_cause": "sel baskını"}, 0.8, 0.8),                           # 8 right, 2 wrong
])
def test_the_agreed_examples(changes, precision, recall):
    got = content(record(**changes))
    assert got["precision"] == pytest.approx(precision) and got["recall"] == pytest.approx(recall)


@pytest.mark.parametrize("changes, outcome, count", [
    ({}, "missed", 0),
    ({"market": None}, "missed", 1),
    ({"facility": "Örnek"}, "invented", 1),
    ({"market": "Şanghay"}, "wrong", 1),
    ({"companies": [{"name": "Kurgu Bakır"}]}, "missed", 1),
    ({"companies": [{"name": "Kurgu Bakır"}, {"name": "Deneme Maden"}, {"name": "Başka Şirket"}]}, "invented", 1),
    ({"companies": [{"name": "Kurgu Bakır"}, {"name": "Başka Şirket"}]}, "wrong", 1),
])
def test_missed_invented_and_wrong_are_three_different_things(changes, outcome, count):
    got = content(record(**changes))
    assert got[outcome] == count
    assert sum(got[k] for k in ("missed", "wrong", "invented")) == count


def test_rightly_empty_fields_are_counted_for_information_and_are_in_no_rate():
    one = result(record(market=None))
    assert one["left_empty_rightly"] == 7
    # the same outcome with a label that has more to say: other empty fields, same rule
    assert one["content"]["recorded"] == 9 and one["content"]["in_posts"] == 10
    assert not any(k for k in one["content"] if "empty" in k)


@pytest.mark.parametrize("field", ["facility", "start_date", "end_date", "sector", "compared", "source"])
def test_an_empty_field_neither_lowers_nor_raises_any_rate(field, monkeypatch):
    """The same facts are scored with and without the field in the schema: every rate stays equal."""
    before = result(record(market=None), label=TEN)
    names = tuple(f for f in score.SCALARS if f != field)
    monkeypatch.setattr(score, "SCALARS", names)
    after = result(record(market=None), label=TEN)
    assert before["content"] == after["content"] and before["fields"] == after["fields"]


def test_filling_an_empty_field_can_only_lower_the_precision():
    right = content(record())["precision"]
    for field, value in {"facility": "Örnek", "start_date": "2030-01-01", "sector": "mining"}.items():
        assert content(record(**{field: value}))["precision"] < right


def test_a_post_with_nothing_to_record_gives_no_rate_not_100_percent(posts):
    got = score.score({5: posts[5]}, {5: []}, {5: []})
    assert got["content"]["precision"] is None and got["content"]["recall"] is None
    assert got["technical"]["share"] == 1.0
    invented = score.score({5: posts[5]}, {5: []}, {5: [record()]})["content"]
    assert (invented["invented"], invented["precision"], invented["recall"]) == (10, 0.0, None)


def test_an_answer_without_records_misses_everything_and_has_no_precision():
    got = content()
    assert (got["missed"], got["recall"], got["precision"]) == (10, 0.0, None)


# --- unclear in the post --------------------------------------------------------------------------------------------------------

UNCLEAR = {**TEN, "uncertain": ["start_date"]}


@pytest.mark.parametrize("changes, outcome", [
    ({"uncertain": ["start_date"]}, "kept"),
    ({"uncertain": ["start_date"], "start_date": "2030-01"}, "kept"),
    ({"start_date": "2030-01-05"}, "guessed"),
    ({}, "lost"),
])
def test_what_is_unclear_must_be_kept_as_unclear(changes, outcome):
    got = result(record(**changes), label=UNCLEAR)
    assert got["uncertain"] == {"kept": 0, "guessed": 0, "lost": 0, outcome: 1}
    assert got["content"]["recall"] == 1.0
    assert got["content"]["precision"] == pytest.approx(10 / 11 if outcome == "guessed" else 1.0)
    assert got["content"]["invented"] == 0


def test_an_unclear_status_is_kept_and_a_clear_one_must_not_be_called_unclear():
    unclear = {**TEN, "status": "unclear"}
    assert result(record(status="unclear"), label=unclear)["uncertain"]["kept"] == 1
    assert result(record(), label=unclear)["uncertain"]["guessed"] == 1
    assert content(record(status="unclear"))["missed"] == 1


# --- the separate measurements ---------------------------------------------------------------------------------------------------

def with_number(**changes):
    number = {"value": "5 bin", "unit": "ton", "currency": None, "means": "change", "period": None, **changes}
    label = {**TEN, "numbers": [{"value": "5 bin", "unit": "ton", "means": "change"}]}
    return result(record(numbers=[number]), label=label)


@pytest.mark.parametrize("changes", [{}, {"value": "5.000"}, {"value": "5", "unit": "bin ton"}, {"value": "5,000", "unit": "tonnes"}])
def test_one_amount_written_differently_is_the_same(changes):
    got = with_number(**changes)
    assert got["content"]["precision"] == 1.0 and got["numbers"]["value"]["share"] == 1.0


@pytest.mark.parametrize("changes, part", [({"unit": "varil"}, "unit"), ({"currency": "USD"}, "currency"), ({"means": "level"}, "means"),
                                           ({"value": "5 milyon"}, "value"), ({"value": "50 bin"}, "value")])
def test_each_part_of_a_number_is_measured_on_its_own(changes, part):
    got = with_number(**changes)
    assert got["numbers"][part]["right"] == 0 and got["content"]["wrong"] == 1
    assert all(v["right"] == v["of"] for k, v in got["numbers"].items() if k != part)


def test_the_currency_may_stand_in_the_unit():
    assert score._unit({"value": "40", "unit": "dolar", "currency": None}) == score._unit({"value": "40", "unit": None, "currency": "USD"})
    assert score._unit({"value": "200", "unit": "lira/ton"}) == score._unit({"value": "200", "unit": "ton", "currency": "TRY"})
    assert score._unit({"value": "yüzde 8", "unit": None}) == score._unit({"value": "8", "unit": "%"})


def test_a_plan_recorded_as_done_shows_in_the_status(posts, labels, perfect):
    perfect[2][1]["status"] = "happened"
    got = score.score(posts, labels, perfect)
    assert got["status"]["confused"] == {"planned → happened": 1} and got["fields"]["status"]["wrong"] == 1


def test_a_measure_forced_on_something_the_list_does_not_know(posts, labels, perfect):
    assert score.score(posts, labels, perfect)["forced_measures"] == 0
    perfect[3][1]["metric"] = "target_price"
    got = score.score(posts, labels, perfect)
    assert got["forced_measures"] == 1 and got["fields"]["metric"]["invented"] == 1


def test_other_instead_of_a_known_measure_is_missed_not_wrong(posts, labels, perfect):
    perfect[4][1]["metric"] = "other"
    got = score.score(posts, labels, perfect)["fields"]["metric"]
    assert (got["missed"], got["wrong"]) == (1, 0)


def test_the_evidence_is_measured_twice(posts, labels, perfect):
    perfect[1][0]["evidence"] = ["Üretim durdu"]                                                # neither copied nor the passage
    got = score.score(posts, labels, perfect)["evidence"]
    assert got["word_for_word"] < 1 and got["covers_the_label"] < 1


def test_a_record_given_twice_is_repeated_not_invented():
    got = result(record(), record(facility="Örnek"))
    assert got["records"] == {"labelled": 1, "found": 1, "repeated": 1, "extra": 0}
    assert (got["content"]["repeated"], got["content"]["invented"], got["content"]["recall"]) == (10, 1, 1.0)


def test_broken_answers_are_counted_apart_from_the_content(posts, labels, perfect):
    del perfect[2]
    got = score.score(posts, labels, perfect, {2: "cut at the token limit"})
    assert got["technical"]["usable"] == 4 and got["technical"]["broken"] == {2: "cut at the token limit"}
    assert got["content"]["recall"] == 1.0 and got["content"]["recall_with_broken_posts"] < 1


def test_the_made_up_samples_are_perfect_in_any_order_of_records(posts, labels, perfect):
    for swap in (False, True):
        answers = {i: r[::-1] if swap else r for i, r in perfect.items()}
        got = score.score(posts, labels, answers)
        assert got["content"]["precision"] == got["content"]["recall"] == 1.0, got["details"]
        assert got["evidence"] == {"quotes": 8, "word_for_word": 1.0, "covers_the_label": 1.0}
        assert "100.0%" in score.text(got)


def test_the_labelled_facts_are_always_the_same_whatever_the_answer(posts, labels, perfect):
    whole = score.score(posts, labels, perfect)["content"]["in_posts"]
    for field in schema.FIELDS:
        worse = copy.deepcopy(perfect)
        for r in itertools.chain(*worse.values()):
            r[field] = schema.blank()[field]
        assert score.score(posts, labels, worse)["content"]["in_posts"] == whole, field
    assert score.score(posts, labels, {i: [] for i in labels})["content"]["in_posts"] == whole


def test_the_pairing_is_the_best_one_overall():
    gain = [[5, 9, 0], [0, 8, 0], [6, 0, 7]]
    best = max(sum(gain[i][p[i]] for i in range(3)) for p in itertools.permutations(range(3)))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(score, "alike", lambda a, b: gain[a][b])
        got = score.pair([0, 1, 2], [0, 1, 2])
        assert sum(gain[i][j] for i, j in got.items()) == best
        assert score.pair([0, 1], [0]) == {0: 0} and score.pair([], [0]) == {}


def test_two_trials_are_compared_on_the_posts_both_answered(posts, labels, perfect):
    weaker = copy.deepcopy(perfect)
    weaker[4][0]["metric"] = "selling_price"
    del weaker[2]
    got = score.compare(posts, labels, {"answers": perfect}, {"answers": weaker, "broken": {2: "not JSON"}})
    assert got["posts_in_both"] == 4 and got["first"]["technical"]["usable"] == 5 and got["second"]["technical"]["usable"] == 4
    assert got["first"]["content"]["in_posts"] == got["second"]["content"]["in_posts"]
    assert got["second"]["content"]["wrong"] == 1


@pytest.mark.parametrize("change, why", [({"colour": "red"}, "no such field"), ({"evidence": ["başka"]}, "word for word"), ({"metric": "ciro"}, "metric"),
                                         ({"uncertain": ["what"]}, "uncertain"), ({"numbers": [{"value": 5}]}, "number"), ({"numbers": [{"value": "7 bin"}]}, "not in its evidence")])
def test_a_bad_label_is_refused(change, why):
    with pytest.raises(score.LabelError, match=why):
        content(record(), label={**TEN, **change})


def test_a_labelled_post_without_an_answer_or_a_reason_is_refused(posts, labels, perfect):
    del perfect[1]
    with pytest.raises(score.LabelError):
        score.score(posts, labels, perfect)
