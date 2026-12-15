"""Cross-report evidence belongs to thesis items, never to unrelated figures or quotes."""
import json

import pytest

from agents.analysis import ai as parts, card, run
from shared import auditor, commands, drive
from shared.ai.fake import FakeAI
from shared.commands import stocks
from tests.analysis.test_ai_parts import ANNUAL, BRAND, NOTES, THESIS, handler, items_in
from tests.analysis.test_run_ai import AnnualSources

pytestmark = pytest.mark.usefixtures("db")
CURRENT = "The company added 123 new franchise restaurants during this quarter."
HISTORY = "Seventeen unique billion-dollar brands are part of the core menu."
ANNUAL_DOC = dict(ANNUAL, text=HISTORY)
ITEM = {"id": "thesis_reason:1", "kind": "thesis_reason", "claim": "The franchise has billion-dollar brands."}


@pytest.mark.parametrize("quote,verdict,expected,source", [
    (HISTORY, "pass", "pass", "annual"),
    (HISTORY, "fail", "fail", "annual"),
    (CURRENT, "pass", "pass", "current"),
    (HISTORY + " | " + CURRENT, "pass", "not_found", None),
    ("Unsubstantiated customer loyalty claim.", "fail", "not_found", None),
])
def test_both_filings_with_provenance_but_no_stitched_evidence(monkeypatch, quote, verdict, expected, source):
    fake = FakeAI(lambda *_: [dict(id=ITEM["id"], verdict=verdict, quote=quote)]).install(monkeypatch)
    result = auditor.audit("reading", [ITEM], CURRENT, annual=ANNUAL_DOC)
    prompt = fake.calls[0][2]
    assert CURRENT in prompt and HISTORY in prompt and ANNUAL_DOC["label"] in prompt
    assert result.result == expected and result.items[0].get("source") == source
    assert result.items[0].get("filing") == (ANNUAL["filing"] if source == "annual" else None)


def test_annual_passage_cannot_clear_a_current_explanation_or_a_figure(monkeypatch):
    items = [ITEM, {"id": "other", "claim": "brand strength", "kind": "company_specific"}]
    fake = FakeAI(lambda *_: [dict(id=i["id"], verdict="pass", quote=HISTORY) for i in items]).install(monkeypatch)
    r = auditor.audit("reading", items, CURRENT, annual=ANNUAL_DOC)
    assert [i["verdict"] for i in r.items] == ["pass", "not_found"]
    auditor.audit("figure", items, CURRENT, annual=ANNUAL_DOC)
    assert HISTORY not in fake.calls[-1][2]


def test_explicit_command_reviews_existing_thesis_without_replacing_it(db, monkeypatch):
    src = AnnualSources()
    monkeypatch.setattr(stocks, "SOURCES", src)
    thesis = dict(THESIS, reasons=["Millions of developers use the CUDA platform."])
    base = handler(thesis=thesis)

    def respond(job, system, prompt):
        answer = base(job, system, prompt)
        if job == "auditor" and any(i["id"] == ITEM["id"] for i in items_in(prompt)):
            assert BRAND in prompt and ANNUAL["label"] in prompt
            next(i for i in answer if i["id"] == ITEM["id"])["quote"] = BRAND
        return answer

    fake = FakeAI(respond).install(monkeypatch)
    run.analyze(db, "NVDA", src, use_ai=True)
    path = drive.find_card("NVDA")
    old = card.last_thesis(path.read_text())
    assert old and parts.saved_thesis_claims(old[1])["reasons"] == thesis["reasons"]
    src.calls.clear()
    fake.calls.clear()
    args = ["analyze", "NVDA", "--audit"]
    code, preview = commands.run(args)
    assert code == 0 and "NVDA --audit --yes" in preview
    assert not fake.calls and not src.calls
    code, response = commands.run(args + ["--yes"])
    assert code == 0 and "requested" in response and response.count("ANALYSIS · NVDA") == 1
    assert [x for k, x in src.calls if k == "filing_text"][-1] == ANNUAL["filing"]
    assert not any(system.startswith("You write the investment thesis") for _, system, _ in fake.calls)
    assert card.last_thesis(path.read_text()) == old
    entry, stage, reason, moat = db.execute("SELECT id, thesis_stage, audit_reason, moat_status FROM card_entries "
                                            "ORDER BY id DESC LIMIT 1").fetchone()
    assert stage == "review" and "requested" in reason and moat is None
    audits = dict(db.execute("SELECT audit, detail FROM audits WHERE card_entry_id=?", (entry,)))
    assert set(audits) == {"figure", "reading"}
    coverage = json.loads(audits["reading"])["annual_source"]
    assert coverage["filing"] == ANNUAL["filing"] and coverage["excerpts"] > 0
    evidence = {i["id"]: i for i in json.loads(audits["reading"])["items"]}
    assert evidence[ITEM["id"]]["filing"] == ANNUAL["filing"]
    assert {"thesis_break:1", "thesis_break:2", "thesis_break:3"} <= set(evidence)


def test_incomplete_saved_lists_never_produce_a_full_pass(monkeypatch):
    from tests.analysis.test_ai_parts import R, TEXT, ctx
    FakeAI(handler()).install(monkeypatch)
    c = ctx(first=False, full_audit=True, previous_thesis="old text without numbered lists")
    part = parts.run_ai(R, TEXT, c, ANNUAL)
    assert part.company_audit == "partial"
    assert any("could not be parsed" in m for m in part.notes)


def test_unavailable_annual_report_limits_review(db, monkeypatch):
    from shared.sec import SecError

    class Offline(AnnualSources):
        def filing_text(self, cik, accession, document):
            if accession == ANNUAL["filing"]:
                raise SecError("unavailable")
            return super().filing_text(cik, accession, document)

    FakeAI(handler()).install(monkeypatch)
    run.analyze(db, "NVDA", AnnualSources(), use_ai=True)
    out = run.analyze(db, "NVDA", Offline(), use_ai=True, full_audit=True)
    assert "annual report unavailable" in out.text
    assert db.execute("SELECT company_audit FROM card_entries ORDER BY id DESC LIMIT 1").fetchone()[0] == "partial"


@pytest.mark.parametrize("review,annual_text,verdict,expected", [
    (True, "", "pass", "partial"),
    (True, " \n\t ", "pass", "partial"),
    (False, "", "pass", "partial"),
    (True, "", "fail", "fail"),
])
def test_empty_annual_report_limits_coverage_without_masking_failures(
        db, monkeypatch, review, annual_text, verdict, expected):
    class EmptyAnnual(AnnualSources):
        def filing_text(self, cik, accession, document):
            if accession == ANNUAL["filing"]:
                return annual_text
            return super().filing_text(cik, accession, document)

    if review:
        FakeAI(handler()).install(monkeypatch)
        run.analyze(db, "NVDA", AnnualSources(), use_ai=True)
        path = drive.find_card("NVDA")
        original = card.last_thesis(path.read_text())
        assert original
    FakeAI(handler(verdict=verdict)).install(monkeypatch)
    out = run.analyze(db, "NVDA", EmptyAnnual(), use_ai=True, full_audit=review)
    assert db.execute("SELECT company_audit FROM card_entries ORDER BY id DESC LIMIT 1").fetchone()[0] == expected
    assert "Annual report has no readable text" in out.text
    if review:
        assert card.last_thesis(path.read_text()) == original


def test_an_unrelated_annual_report_cannot_yield_full_coverage(monkeypatch):
    from tests.analysis.test_ai_parts import R, TEXT, ctx
    FakeAI(handler()).install(monkeypatch)
    part = parts.run_ai(R, TEXT, ctx(), dict(ANNUAL, text="Unrelated."))
    assert part.company_audit == "partial"


def test_annual_excerpt_budget_covers_distinct_claims():
    menu = "The core menu includes seventeen billion-dollar brands."
    fees = "Our franchisees pay recurring royalties."
    noise = "We receive recurring royalties and royalties from franchisees. " * 4
    text = "\n".join([noise] * 10 + [fees, menu])
    hits = auditor._annual_excerpts(text, [{"claim": "billion-dollar brands"}, {"claim": "franchisees pay royalties"}], 400)
    assert menu in hits and any("royalties" in h for h in hits)
    assert len("\n---\n".join(hits)) <= 400
