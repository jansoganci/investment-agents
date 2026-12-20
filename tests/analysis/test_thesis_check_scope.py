"""The thesis check after the WMT pilot (2026-12-19): one shared scope rule (P1), section headings in excerpts (P2), the
check's reason audited and an unconfirmed check never making the thesis worse (P3), unconfirmed claims marked (P4).

WMT's 10-Q: the consolidated gross profit rate rose 28 / 44 bp; the Sam's Club U.S. segment's fell 110 / 31 bp. The thesis
check read the segment sentence as a company-wide fall, and its reason reached the card and Telegram unaudited.
No network, no paid AI: every model answer here is a stand-in."""

import pytest

from agents.analysis import ai as parts
from agents.analysis import card
from shared import auditor
from shared.ai.fake import FakeAI
from shared.commands import kpis
from shared.sec import filing
from tests.analysis.test_ai_parts import NOTES, R, TEXT, THESIS, ctx, handler, items_in
from tests.analysis.test_kpi_messages import entry

pytestmark = pytest.mark.usefixtures("db")

SEGMENT_SENTENCE = ("Gross profit rate decreased 110 and 31 basis points for the three and nine months ended October 31, 2026, "
                    "respectively, when compared to the same periods in the previous fiscal year.")
TOTAL_SENTENCE = ("Gross profit rate increased 28 and 44 basis points for the three and nine months ended October 31, 2026, "
                  "respectively, when compared to the same periods in the previous fiscal year.")
WMT_LIKE = "\n".join([
    "Table of Contents", "Item 2. Management's Discussion and Analysis", "Table of Contents",
    "Consolidated Results of Operations",
    "Three Months Ended October 31, Nine Months Ended October 31,",
    "Net sales $ 186,757 $ 177,769 $ 548,541 $ 517,500",
    "Percentage of net sales",
    "Gross profit 24.5 % 24.2 % 24.7 % 24.3 %",
    TOTAL_SENTENCE,
    "Sam's Club U.S. Segment",
    "Three Months Ended October 31, Nine Months Ended October 31,",
    "Net sales $ 25,437 $ 23,040 $ 74,263 $ 68,532",
    "Percentage of net sales",
    "Gross profit 10.6 % 11.7 % 11.1 % 11.4 %",
    SEGMENT_SENTENCE,
    "Table of Contents",
])
WATCH = {"status": "watch", "point": None, "reason": "Gross profit rate fell 31 bp, contradicting the improvement in the thesis.",
         "quote": NOTES}
BROKEN = {"status": "broken", "point": 2, "reason": "Margins fell.", "quote": NOTES}


class NoSample:
    """An rng that never samples a routine audit."""
    def randrange(self, n):
        return 1


def review_ctx(**kw):
    return ctx(first=False, previous_thesis=parts.thesis_text(THESIS), previous_thesis_date="2026-12-01", **kw)


# --- P1: one scope rule ---------------------------------------------------------------------------------------------------

def test_one_scope_rule_reaches_both_audit_cards_and_both_checks():
    rule = auditor.scope_rule()
    assert "SCOPE" in rule and "Sam's Club" in rule and "44 basis points" in rule and "square brackets" in rule
    for text in (auditor.card_text("figure"), auditor.card_text("reading"), parts.CHECK_SYSTEM, parts.DROP_SYSTEM):
        assert rule in text
        assert text.count("44 basis points") == 1          # the trap lives in one file, not copied into each card


def test_the_thesis_check_prompt_reaches_the_model_with_the_scope_rule(monkeypatch):
    fake = FakeAI(handler(check=WATCH)).install(monkeypatch)
    parts.thesis_check(R, [], TEXT, review_ctx())
    assert any("SCOPE RULE" in system and "Sam's Club" in system for _, system, _ in fake.calls)


# --- P2: excerpts carry their section heading -----------------------------------------------------------------------------

def test_a_segment_paragraph_carries_its_heading_and_the_consolidated_one_its_own():
    got = filing.excerpts(WMT_LIKE, ["gross profit rate"])
    assert f"[Consolidated Results of Operations] {TOTAL_SENTENCE}" in got
    assert f"[Sam's Club U.S. Segment] {SEGMENT_SENTENCE}" in got


def test_table_labels_and_page_headers_are_not_headings():
    heads = set(filing.section_headings(WMT_LIKE).values())
    assert heads == {"Consolidated Results of Operations", "Sam's Club U.S. Segment"}   # not "Percentage of net sales"


def test_a_heading_does_not_reach_a_distant_paragraph():
    far = "\n".join(["Sam's Club U.S. Segment", "Three Months Ended October 31,"] + ["Row 1 2 3"] * (filing.HEADING_REACH + 5)
                    + [TOTAL_SENTENCE])
    assert filing.excerpts(far, ["gross profit rate"]) == [TOTAL_SENTENCE]


def test_the_heading_is_context_only_and_quotes_are_still_checked_against_the_filing():
    assert filing.quote_in(WMT_LIKE, SEGMENT_SENTENCE)
    assert not filing.quote_in(WMT_LIKE, f"[Sam's Club U.S. Segment] {SEGMENT_SENTENCE}")


# --- P3: the check's reason is audited; an unconfirmed check never makes the thesis worse ---------------------------------

def test_the_reading_audit_gets_the_thesis_check_item(monkeypatch):
    seen = []
    base = handler(check=WATCH)

    def h(job, system, prompt):
        if job == "auditor":
            seen.extend(items_in(prompt))
        return base(job, system, prompt)
    FakeAI(h).install(monkeypatch)
    parts.run_ai(R, TEXT, review_ctx(full_audit=True))
    item = next(i for i in seen if i["id"] == "thesis_check")
    assert item["kind"] == "thesis_check" and WATCH["reason"] in item["claim"] and item["quote"] == NOTES


def test_an_unconfirmed_watch_keeps_the_status_and_the_raw_answer_as_audit_trail(monkeypatch):
    FakeAI(handler(check=WATCH, verdict={"thesis_check": "not_found"})).install(monkeypatch)
    part = parts.run_ai(R, TEXT, review_ctx(full_audit=True))
    assert part.thesis_status == "intact" and part.check["kept"] is True and part.check["verified"] is False
    assert part.check["model_status"] == "watch" and part.check["reason"] == WATCH["reason"]   # the model's words are kept
    section = card._thesis_section(part, "2026-12-01")
    assert section.startswith("Unchanged — see the thesis of 2026-12-01. Status: intact (kept). The model said watch")
    assert f"Unverified model reason: {WATCH['reason']}" in section and "Model quote (unverified)" in section
    assert not part.unverified                         # a disputed thesis reason is handled apart, not a card-level fail


def test_a_confirmed_watch_is_applied(monkeypatch):
    FakeAI(handler(check=WATCH)).install(monkeypatch)
    part = parts.run_ai(R, TEXT, review_ctx(full_audit=True))
    assert part.thesis_status == "watch" and part.check["verified"] is True and not part.check.get("kept")
    assert card._thesis_section(part, "2026-12-01") == (f"Unchanged — see the thesis of 2026-12-01. Status: watch. "
                                                       f"{WATCH['reason']}\nQuote: \"{NOTES}\"")


def test_a_check_that_is_not_audited_never_makes_the_thesis_worse(monkeypatch):
    FakeAI(handler(check=WATCH)).install(monkeypatch)
    part = parts.run_ai(R, TEXT, review_ctx(rng=NoSample()))
    assert "reading" not in {a.audit for a in part.audits}        # NVDA's data_check runs the figure audit only
    assert part.thesis_status == "intact" and part.check["audit"] == "not_run" and part.check["kept"] is True


def test_a_quoted_break_the_auditor_rejects_keeps_the_status_and_makes_no_sell(monkeypatch):
    # the quote is in the filing (the WMT segment sentence was too); the auditor says it does not support the break
    FakeAI(handler(check=BROKEN, verdict={"thesis_check": "fail"})).install(monkeypatch)
    part = parts.run_ai(R, TEXT, review_ctx(in_portfolio=True, grades=["solid"]))
    assert part.thesis_status == "intact" and part.sell is None and part.check["audit"] == "fail"
    assert not part.unverified


def test_a_rejected_repeat_of_a_previously_broken_thesis_makes_no_new_sell(monkeypatch):
    FakeAI(handler(check=BROKEN, verdict={"thesis_check": "fail"})).install(monkeypatch)
    part = parts.run_ai(R, TEXT, review_ctx(in_portfolio=True, grades=["solid"], previous_thesis_status="broken"))
    assert part.thesis_status == "broken" and part.check["verified"] is False and part.check["kept"] is True
    assert part.sell is None and part.check["point"] is None
    assert BROKEN["reason"] not in " ".join(part.lines())


def test_a_confirmed_break_still_leads_to_the_sell_check(monkeypatch):
    FakeAI(handler(check=BROKEN)).install(monkeypatch)
    part = parts.run_ai(R, TEXT, review_ctx(in_portfolio=True, grades=["solid"]))
    assert part.thesis_status == "broken" and part.sell is not None and part.sell["trigger"] == "thesis_broken"


@pytest.mark.parametrize("model, baseline, verdict, kept", [
    ("watch", "intact", "not_found", "intact"), ("broken", "watch", "error", "watch"), ("watch", "watch", "not_run", "watch"),
    ("intact", "watch", "not_run", "watch"), ("intact", "broken", "not_found", "broken"),
    ("watch", "broken", "fail", "broken"), ("intact", "broken", "pass", "intact"),
    ("broken", "intact", "pass", "broken")])
def test_the_gate_preserves_the_last_audited_status_without_pass(model, baseline, verdict, kept):
    out = parts.gate_check({"status": model, "point": 1, "reason": "r", "quote": ""}, verdict, baseline)
    assert out["status"] == kept and out["model_status"] == model and out["verified"] is (verdict == "pass")


def test_the_baseline_is_the_last_audited_status_of_the_current_thesis():
    written = entry("2026-12-01", {"thesis_stage": "new"}, parts.thesis_text(THESIS))
    legacy = entry("2026-12-05", {"thesis_status": "watch", "thesis_check": {"status": "watch", "reason": "old"}}, "Unchanged")
    assert card.audited_thesis_status(written + legacy, "2026-12-01") == "intact"      # no audit trail: never the baseline
    audited = entry("2026-12-08", {"thesis_check": {"status": "watch", "reason": "r", "verified": True}}, "Unchanged")
    assert card.audited_thesis_status(written + legacy + audited, "2026-12-01") == "watch"
    assert card.audited_thesis_status(audited + written, "2026-12-10") == "intact"      # an older thesis's status does not count


def test_the_card_records_which_items_each_audit_judged(monkeypatch):
    FakeAI(handler(check=WATCH, verdict={"thesis_check": "not_found"})).install(monkeypatch)
    part = parts.run_ai(R, TEXT, review_ctx(full_audit=True))
    data = card.data_block(R, {"label": "x", "report": "10-Q"}, part)
    reading = next(a for a in data["audits"] if a["audit"] == "reading")
    assert "thesis_check" in reading["checked"] and "thesis_reason:1" in reading["checked"]
    assert data["thesis_check"]["verified"] is False and data["thesis_check"]["model_status"] == "watch"
    assert data["thesis_status"] == "intact"


# --- P3 + P4 in Telegram: unconfirmed claims are marked, never plain facts ------------------------------------------------

def _report(check, audits, thesis_day="2026-12-01"):
    old = entry(thesis_day, {"thesis_stage": "new"}, parts.thesis_text(THESIS))
    data = {"grade": "mid", "thesis_stage": "review", "thesis_check": check, "thesis_status": check["status"],
            "audits": audits, "company_audit": "partial"}
    return kpis.report(old + entry("2026-12-19", data, "Unchanged — see the thesis."), {}, data, "TEST")


def test_an_unconfirmed_check_reason_is_not_shown_as_a_fact_in_telegram():
    check = dict(WATCH, status="intact", model_status="watch", audit="not_found", verified=False, kept=True)
    text = _report(check, [{"audit": "reading", "result": "not_found", "checked": ["thesis_check"],
                            "items": [{"id": "thesis_check", "verdict": "not_found", "reason": "segment number"}]}])
    assert "Tez kontrolü · Sağlam" in text and WATCH["reason"] not in text
    assert "Gerekçe denetimde doğrulanmadı · ham metin kartta. Modelin önerisi (İzlemede) uygulanmadı." in text


def test_a_confirmed_check_reason_is_shown():
    check = dict(WATCH, model_status="watch", audit="pass", verified=True)
    assert WATCH["reason"] in _report(check, [{"audit": "reading", "result": "pass", "checked": ["thesis_check"], "items": None}])


def test_each_thesis_claim_carries_its_audit_mark():
    checked = ["thesis_reason:1", "thesis_reason:2", "thesis_break:1", "thesis_break:2", "thesis_break:3"]
    audits = [{"audit": "reading", "result": "fail", "checked": checked, "items": [
        {"id": "thesis_reason:2", "verdict": "not_found", "reason": "not in the excerpts"},
        {"id": "thesis_break:3", "verdict": "fail", "reason": "contradicted"}]}]
    text = _report(dict(status="intact", reason="", verified=True), audits)
    assert f"1. {THESIS['reasons'][0]}\n" in text                                   # confirmed: no mark
    assert f"2. {THESIS['reasons'][1]} · doğrulanmadı" in text
    assert f"3. {THESIS['breaks'][2]} · ⚠️ denetçi reddetti" in text
    assert f"1. {THESIS['breaks'][0]}\n" in text


def test_claims_no_audit_judged_are_marked_as_not_audited():
    text = _report(dict(status="intact", reason="", verified=True), [{"audit": "figure", "result": "pass", "checked": ["debt"]}])
    assert f"1. {THESIS['reasons'][0]} · denetlenmedi" in text and f"3. {THESIS['breaks'][2]} · denetlenmedi" in text


def test_an_older_entry_without_checked_ids_is_read_by_what_it_lists():
    # entries written before this change list only the items that did not pass (WMT entry 103)
    audits = [{"audit": "reading", "result": "not_found", "items": [{"id": "thesis_reason:2", "verdict": "not_found"}]}]
    text = _report(dict(status="watch", reason="old reason"), audits)
    assert f"1. {THESIS['reasons'][0]}\n" in text and f"2. {THESIS['reasons'][1]} · doğrulanmadı" in text
    assert "old reason" not in text                                                 # no audit trail: never a plain fact


def test_a_kept_check_that_proposed_the_same_status_does_not_say_not_applied():
    # MU, 2026-12-20: the model said intact, the auditor did not confirm, the status stayed intact
    check = dict(WATCH, status="intact", model_status="intact", audit="not_found", verified=False, kept=True)
    text = _report(check, [{"audit": "reading", "result": "not_found", "checked": ["thesis_check"],
                            "items": [{"id": "thesis_check", "verdict": "not_found", "reason": "no quote"}]}])
    assert "Gerekçe denetimde doğrulanmadı · ham metin kartta. Durum son doğrulanmış hâliyle aynı." in text
    assert "uygulanmadı" not in text and WATCH["reason"] not in text
