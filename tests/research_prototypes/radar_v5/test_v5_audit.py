"""The audit against the post. The owner's rules: empty fields are in no rate, and what the gate holds back never makes a rate better
than it is."""

import copy

import pytest

from research_prototypes.radar_v5 import audit, check, schema


@pytest.fixture
def verdicts(perfect, developments):
    """Everything right: development n is stated by record n."""
    filled = audit.form(perfect, developments)
    for v in filled.values():
        for r in v["records"]:
            r["errors"] = []
        for n, d in enumerate(v["developments"], 1):
            d["recorded_by"] = [n]
    return filled


@pytest.fixture
def measured(posts, perfect, developments, verdicts):
    def _measured(errors=None, broken=()):
        """`errors`: {(post, record): [critical errors]}"""
        for (i, n), found in (errors or {}).items():
            verdicts[str(i)]["records"][n - 1]["errors"] = found
        answers = {i: r for i, r in perfect.items() if i not in broken}
        return audit.measure(answers, {i: "not JSON" for i in broken}, posts, developments, verdicts)
    return _measured


def invented_company(perfect):
    perfect[4][0]["companies"] = [{"name": "Yok Çelik", "mention": "Yok Çelik"}]


def test_everything_right_reaches_every_target(measured):
    got = measured()
    assert got["before"] == got["after"] and got["before"]["precision"] == (7, 7) and got["before"]["coverage"] == (6, 6)
    assert all(audit.reached(name, got) for name in (*audit.AT_LEAST, *audit.AT_MOST))
    assert "NOT reached" not in audit.text(got)


def test_every_rate_counts_only_what_is_recorded(measured, perfect):
    got = measured()["before"]
    records = [r for some in perfect.values() for r in some]
    for error, field in {"company": "companies", "commodity": "commodities", "cause": "stated_cause"}.items():
        assert got[error] == (n := sum(bool(r[field]) for r in records), n) and n < len(records), error
    assert got["number"] == (n := sum(len(r["numbers"]) for r in records), n)


def five_numbers(perfect):
    """The one number of post 2 five times, the last without a unit: 5 numbers and 4 units beside the 5 of the other posts."""
    number = perfect[2][0]["numbers"][0]
    perfect[2][0]["numbers"] = [number] * 4 + [{**number, "unit": None}]


@pytest.mark.parametrize("wrong, numbers, units", [
    ([], (10, 10), (9, 9)), (["number 1"], (9, 10), (9, 9)), (["number 1", "number 1"], (9, 10), (9, 9)), (["unit 4"], (10, 10), (8, 9)),
    ([f"number {n}" for n in range(1, 6)], (5, 10), (9, 9))])
def test_right_numbers_beside_a_wrong_one_count_but_the_record_is_wrong(measured, perfect, wrong, numbers, units):
    five_numbers(perfect)
    got = measured({(2, 1): wrong})["before"]
    assert got["number"] == numbers and got["unit"] == units
    assert got["precision"] == (6 if wrong else 7, 7)      # one wrong number is enough


@pytest.mark.parametrize("error", ["number", "number 6", "number 0", "unit 5", "unit"])
def test_a_wrong_number_must_be_named_and_exist(measured, perfect, error):
    five_numbers(perfect)
    with pytest.raises(audit.AuditError, match="possible here"):
        measured({(2, 1): [error]})


def test_wrong_companies_alone_miss_the_target_of_the_company(measured):
    got = measured({(4, 1): ["company"]})
    assert audit.reached("company", got) is False and audit.reached("commodity", got) is True


@pytest.mark.parametrize("field", ["companies", "commodities", "stated_cause", "numbers", "end_date"])
def test_leaving_a_field_empty_changes_no_other_rate(measured, perfect, field):
    before = copy.deepcopy(measured()["before"])
    for r in perfect[2]:
        r[field] = schema.blank()[field]
    after = measured()["before"]
    of_the_field = {e for e, fields in audit.CRITICAL.items() if field in fields}
    assert {k: v for k, v in before.items() if k not in of_the_field} == {k: v for k, v in after.items() if k not in of_the_field}
    assert all(after[e][0] == after[e][1] for e in of_the_field)


def test_nothing_recorded_is_not_measured_and_never_100_percent(posts, developments):
    got = audit.measure({5: []}, {}, posts, developments, audit.form({5: []}, developments))
    assert got["before"]["precision"] == (0, 0) and audit.reached("precision", got) is None and "not measured" in audit.text(got)


def test_a_record_the_gate_holds_back_never_improves_the_model(measured, perfect):
    """The wrong record is held: what goes on is clean, but the target is still missed, and its development is lost on both sides."""
    invented_company(perfect)
    got = measured({(4, 1): ["company", "unsupported"]})
    assert got["before"]["precision"] == (6, 7) and got["after"]["precision"] == (6, 6)
    assert got["before"]["coverage"] == got["after"]["coverage"] == (5, 6)
    assert audit.reached("precision", got) is False and audit.reached("unsupported", got) is False
    assert got["gate"] == {"records": 7, "held": 1, "held_right": 1, "held_wrongly": 0, "errors_let_through": 0}


def test_a_right_record_held_back_costs_coverage(measured, perfect):
    perfect[4][0]["stated_cause"] = "başka sözlerle"       # the reader finds no error, the gate does not find the words
    got = measured()
    assert got["before"]["coverage"] == (6, 6) and got["after"]["coverage"] == (5, 6) and got["gate"]["held_wrongly"] == 1
    assert audit.reached("coverage", got) is False         # 5 of 6 is below 85%: the gate itself can miss a target


def test_the_gate_does_not_see_a_plan_recorded_as_done_and_the_report_says_so(measured, perfect):
    perfect[2][1]["status"] = "happened"
    got = measured({(2, 2): ["status"]})
    assert got["gate"]["held"] == 0 and got["gate"]["errors_let_through"] == 1 and got["after"]["status"] == (6, 7)


def test_a_wrong_cause_is_also_something_the_post_does_not_say(measured):
    got = measured({(2, 1): ["cause"]})["before"]
    assert got["unsupported"] == (1, 7) and got["cause"][1] - got["cause"][0] == 1 and got["precision"] == (6, 7)


def test_a_post_without_a_usable_answer_loses_its_developments(measured):
    got = measured(broken=(2,))
    assert got["before"]["technical"] == (4, 5) and got["before"]["coverage"] == (4, 6) and got["before"]["precision"] == (5, 5)


@pytest.mark.parametrize("errors, why", [(None, "not judged yet"), (["typo"], "not a critical error"), (["company"], "Leaving out is not an error")])
def test_a_verdict_that_cannot_be_used_gives_no_rate(measured, errors, why):
    with pytest.raises(audit.AuditError, match=why):       # record 1 of post 1 names no company
        measured({(1, 1): errors})


def test_developments_that_were_changed_or_do_not_exist_are_refused(measured, verdicts, developments):
    verdicts["2"]["developments"][0]["recorded_by"] = [9]
    with pytest.raises(audit.AuditError, match="no such record"):
        measured()
    developments[2].pop()
    with pytest.raises(audit.AuditError, match="not those of the verdicts"):
        measured()


def test_the_targets_are_the_owners():
    assert audit.AT_LEAST == {"technical": 0.99, "precision": 0.90, "coverage": 0.85, "number": 0.98, "unit": 0.98,
                              "company": 0.95, "commodity": 0.95, "status": 0.95}
    assert audit.AT_MOST == {"unsupported": 0.02}


# --- the gate ---------------------------------------------------------------------------------------------------------------------

def test_the_gate_lets_right_records_pass(posts, perfect):
    assert audit.held(perfect, posts) == []


@pytest.mark.parametrize("change, field", [
    ({"evidence": []}, "evidence"), ({"evidence": ["uydurma cümle"]}, "evidence"), ({"stated_cause": "grev"}, "stated_cause"),
    ({"companies": [{"name": "Yok", "mention": "Yok AŞ"}]}, "companies"),
    ({"numbers": [{"value": "130 bin", "unit": "ton", "currency": None, "qualifier": "exact", "means": "level", "period": None}]}, "numbers")])
def test_the_gate_holds_what_the_post_does_not_have(posts, perfect, change, field):
    why = check.gate({**perfect[2][0], **change}, posts[2])
    assert any(w.startswith(f"{field}:") for w in why)


def test_the_gate_leaves_alone_what_depends_on_a_list_of_names(posts, perfect):
    r = {**perfect[2][0], "places": ["Atlantis"], "commodities": [{"name": "unobtainium", "product": None, "mention": "bakır"}]}
    assert check.findings(r, posts[2]) and check.gate(r, posts[2]) == []
