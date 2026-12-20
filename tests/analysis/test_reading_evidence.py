"""A1: the reading auditor must receive the filing evidence. No network, no paid AI.

WMT run 2146 and MU run 2148 are rebuilt from the local source archive when it is on this machine. The raw filings are
not committed. Delivery of evidence is not an AI verdict: these tests only check what the prompt contains, and that a
bad quote still cannot pass.
"""

import gzip
import hashlib
import json
import re
from pathlib import Path

import pytest

from shared import auditor, config
from shared.ai.fake import FakeAI
from shared.sec import filing
from tests.analysis.test_ai_parts import NOTES, TEXT, items_in
from tests.fixtures.loader import filing_text

ARCHIVE = Path.home() / "investment-agents-data" / "source_archive"
WMT_10Q = ARCHIVE / "d8" / "d864d8c8abf773b2126223d4486c1e221bc2b120af72798daae530e476135533.gz"
MU_10Q = ARCHIVE / "c0" / "c01e9c5ff504795d8c42ce29dbbfb49690b937370679ec1d6053fc891178a089.gz"
WMT_10K = ARCHIVE / "75" / "7564f3f493d7ee38dc1b50e93109ce216ebea29bb48665b49d6c21846e16a8c2.gz"

WMT_FACTS = {
    "debt": "our total outstanding long-term debt increased $7.0 billion",
    "consolidated_margin": "increased 28 and 44 basis points",
    "walmart_plus": "double-digit percentage growth in membership fee revenue from Walmart+",
    "comps": "Walmart U.S. comparable sales increased 3.4% and 3.6%",
    "operating_margin": "Operating income 4.2 % 3.8 % 4.5 % 4.1 %",
    "sams_margin": "decreased 110 and 31 basis points",
}
U1_QUOTE = ("During the nine months ended October 31, 2026, our total outstanding long-term debt increased $7.0 billion, "
            "primarily due to the issuance of new long-term debt in April 2026 and October 2026, less current year debt repayments.")

# The reading items of WMT run 2146, rebuilt from the card. Claims are the public thesis text, not private notes.
WMT_ITEMS = [
    {"id": "U1", "claim": "The filing states that total outstanding long-term debt increased $7.0 billion during the nine months ended October 31, 2026.",
     "quote": U1_QUOTE, "kind": "company_specific", "what": "flag data_check: debt", "terms": []},
    {"id": "thesis_reason:1", "kind": "thesis_reason",
     "claim": "Total revenue grew 6.1% over nine months on positive comparable sales and 22% eCommerce growth, showing the core retail engine keeps gaining customer transactions."},
    {"id": "thesis_reason:2", "kind": "thesis_reason",
     "claim": "Gross profit rate improved 44 basis points over nine months and Walmart+ membership income grew double digits, so the mix is shifting toward higher-margin omnichannel revenue."},
    {"id": "thesis_reason:3", "kind": "thesis_reason",
     "claim": "Free cash flow covers dividends and share count is down 6.9% over five years, giving long-term owners a larger claim on the cash flows."},
    {"id": "thesis_break:1", "kind": "thesis_break",
     "claim": "Walmart U.S. comparable sales turn negative for two consecutive fiscal years, indicating customers are switching to cheaper or more convenient rivals."},
    {"id": "thesis_break:2", "kind": "thesis_break",
     "claim": "Operating margin falls below 4% two years running, showing the cost advantage has worn away and price competition is hurting profitability."},
    {"id": "thesis_break:3", "kind": "thesis_break",
     "claim": "Total debt rises above $70 billion and interest cover falls below 8x, reducing the financial strength that funds EDLC and buybacks."},
    {"id": "thesis_check", "kind": "thesis_check", "quote": "",
     "claim": "thesis intact: None of the three break conditions has occurred: operating margin is 4.5% and not below 4%, interest cover is 17.2x, and total debt remains below $70 billion; there is no evidence of two consecutive negative Walmart U.S. comparable sales."},
]

MU_ITEMS = [
    {"id": "thesis_reason:1", "kind": "thesis_reason",
     "claim": "The AI data-center buildout is driving a memory upcycle, with revenue growth and operating margin at cyclical highs."},
    {"id": "thesis_reason:2", "kind": "thesis_reason",
     "claim": "The balance sheet has been de-risked after $10.04 billion of debt repayments, with good interest cover and debt years."},
    {"id": "thesis_break:1", "kind": "thesis_break",
     "claim": "Operating margin falls below 25% for two consecutive fiscal years as memory prices normalize and rivals add capacity."},
    {"id": "thesis_check", "kind": "thesis_check", "quote": "",
     "claim": "thesis intact: No break condition is triggered: latest operating margin, interest cover, and debt years are all good."},
]
MU_FACTS = {
    "revenue": "Total revenue for the first quarter of 2027 increased 366%",
    "gross_margin": "Our consolidated gross margin percentage improved to 87%",
}


def _archive_text(path: Path) -> str:
    raw = gzip.decompress(path.read_bytes())
    assert hashlib.sha256(raw).hexdigest() == path.name[:-3]
    return filing.html_to_text(raw.decode("utf-8", errors="replace"))


def _prompt(monkeypatch, kind, items, text, annual=None):
    fake = FakeAI(lambda *_: [{"id": i["id"], "verdict": "not_found", "quote": "", "reason": "stub"} for i in items]).install(monkeypatch)
    auditor.audit(kind, items, text, annual=annual)
    return fake.calls[0][2]


def _old_reading_prompt(items, text, annual=None):
    """The selection used before A1: alphabetical first 60 words, one shared excerpt budget, no quote paragraphs, no MD&A."""
    cfg = config.settings().get("ai") or {}
    terms = {t for i in items for t in i.get("terms", [])}
    terms |= {w for i in items for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", i.get("claim", ""))}
    limit = cfg.get("excerpt_chars", 12000)
    rows = filing.rows_with(text, [x for i in items for x in i.get("values", [])], cfg.get("row_chars", 4000))
    thesis = [i for i in items if i.get("kind") in ("thesis_reason", "thesis_break")]
    use_annual = bool(thesis and annual and annual.get("filing") and annual.get("text"))
    budget = limit - sum(len(r) + 5 for r in rows)
    annual_budget = budget // 2 if use_annual else 0
    excerpts = filing.excerpts(text, sorted(terms)[:60], budget - annual_budget)
    prompt = "FILING EXCERPTS:\n" + "\n---\n".join(excerpts)
    if use_annual:
        extra = auditor._annual_excerpts(annual["text"], thesis, annual_budget)
        prompt += "\n" + "\n".join(extra)
    return prompt, sorted(terms)


def _delivered(prompt, facts):
    blob = filing.normalize(prompt)
    return {name: filing.normalize(sentence) in blob for name, sentence in facts.items()}


pytestmark = pytest.mark.usefixtures("db")


def test_item2_mda_skips_the_table_of_contents_and_keeps_scope_headings():
    toc = "\n".join([
        "Item 2. Management's Discussion and Analysis of Financial Condition and Results of Operations",
        "Item 3. Quantitative and Qualitative Disclosures About Market Risk",
        "Item 2. Unregistered Sales of Equity Securities and Use of Proceeds",
    ])
    body = "\n".join([
        "Item 2. Management's Discussion and Analysis of Financial Condition and Results of Operations",
        "Consolidated Results of Operations",
        "Gross profit rate increased 28 and 44 basis points for the nine months ended October 31, 2026.",
        "Sam's Club U.S. Segment",
        "Gross profit rate decreased 110 and 31 basis points for the nine months ended October 31, 2026.",
        "Liquidity " + ("discussion of cash and debt. " * 80),
        "Item 3. Quantitative and Qualitative Disclosures About Market Risk",
        "Market risk is limited.",
    ])
    text = toc + "\n" + body
    mda = filing.item2_mda(text)
    assert mda is not None
    assert mda.startswith("Item 2. Management's Discussion")
    assert "Unregistered Sales" not in mda
    assert "Consolidated Results of Operations" in mda and "Sam's Club U.S. Segment" in mda
    assert "increased 28 and 44 basis points" in mda and "decreased 110 and 31 basis points" in mda
    assert "Market risk is limited." not in mda


def test_item2_mda_reads_a_split_heading_and_returns_none_without_a_real_section():
    split = "\n".join([
        "Item 2.",
        "Management's Discussion and Analysis of Financial Condition and Results of Operations",
        "Overview " + ("the quarter improved. " * 120),
        "Item 3.",
        "Quantitative and Qualitative Disclosures About Market Risk",
    ])
    assert filing.item2_mda(split) is not None
    annual = "\n".join([
        "Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations",
        "The year was strong. " * 200,
        "Item 7A. Quantitative and Qualitative Disclosures About Market Risk",
    ])
    assert filing.item2_mda(annual) is None  # a 10-K is not Item 2; the caller falls back


def test_a_verified_quote_paragraph_reaches_the_reading_auditor(monkeypatch):
    # The claim words do not appear in the quote, so keyword excerpts alone would miss it.
    quote = "Cash on hand covers the next twelve months of store openings and ordinary dividends."
    text = "\n".join([
        "Liquidity and Capital Resources",
        quote,
        "Other Matters",
        "The company sells goods in many countries and faces ordinary retail risks. " * 5,
    ])
    item = {"id": "U1", "claim": "Leverage rose after the latest notes issue.", "quote": quote, "kind": "company_specific"}
    assert filing.item2_mda(text) is None
    prompt = _prompt(monkeypatch, "reading", [item], text)
    assert "FILING QUOTE PARAGRAPHS:" in prompt
    assert quote in prompt
    assert "[Liquidity and Capital Resources]" in prompt


def test_more_than_100_claim_words_do_not_drop_margin_interest_or_operating(monkeypatch):
    words = [f"aa{chr(97 + n // 26)}{chr(97 + n % 26)}word" for n in range(110)]
    claim = "margin interest operating " + " ".join(words)
    text = "\n".join([
        "The operating margin and interest cover are discussed with the gross margin in this paragraph of the filing.",
        "Unrelated sentence about stores and clubs that does not carry the claim words.",
    ])
    items = [{"id": "thesis_check", "kind": "thesis_check", "claim": claim, "quote": ""}]
    assert len(auditor._reading_terms(items)) > 100
    assert "margin" in auditor._reading_terms(items)
    assert "interest" in auditor._reading_terms(items)
    assert "operating" in auditor._reading_terms(items)
    # fallback path: no Item 2, so keyword excerpts must still see the late-alphabet words
    prompt = _prompt(monkeypatch, "reading", items, text)
    assert "FILING EXCERPTS:" in prompt and "FILING MD&A:" not in prompt
    assert "operating margin and interest cover" in prompt
    old, old_terms = _old_reading_prompt(items, text)
    assert old_terms[:60] == sorted(old_terms)[:60]
    assert {"margin", "interest", "operating"}.isdisjoint(old_terms[:60])


def test_missing_mda_falls_back_to_keyword_excerpts(monkeypatch):
    text = filing_text("GE")["text"]
    assert filing.item2_mda(text) is None
    prompt = _prompt(monkeypatch, "reading", [{"id": "why", "claim": "cash and debt", "quote": "", "terms": ["cash"]}], text)
    assert "FILING EXCERPTS:" in prompt and "FILING MD&A:" not in prompt


def test_figure_audit_still_uses_the_old_excerpt_limit_and_not_mda(monkeypatch):
    items = [{"id": "debt", "claim": "debt 33.4 bn senior notes", "terms": ["senior notes"], "values": []}]
    prompt = _prompt(monkeypatch, "figure", items, TEXT)
    assert "FILING EXCERPTS:" in prompt
    assert "FILING MD&A:" not in prompt and "FILING QUOTE PARAGRAPHS:" not in prompt
    assert "Rule card 1" in auditor.card_text("figure")


def test_invented_short_and_missing_quotes_cannot_pass_a_reading_item(monkeypatch):
    item = [{"id": "U1", "claim": "debt rose", "quote": U1_QUOTE, "kind": "company_specific"}]
    FakeAI(lambda *_: [{"id": "U1", "verdict": "pass", "quote": "Walmart invented a $90 billion debt increase.", "reason": "made up"}]).install(monkeypatch)
    invented = auditor.audit("reading", item, TEXT)
    assert invented.items[0]["verdict"] == "not_found" and "no verified quote" in invented.items[0]["reason"]
    FakeAI(lambda *_: [{"id": "U1", "verdict": "pass", "quote": "too short", "reason": "short"}]).install(monkeypatch)
    short = auditor.audit("reading", item, TEXT)
    assert short.items[0]["verdict"] == "not_found"
    FakeAI(lambda *_: [{"id": "U1", "verdict": "pass", "quote": "", "reason": "none"}]).install(monkeypatch)
    missing = auditor.audit("reading", item, TEXT)
    assert missing.items[0]["verdict"] == "not_found"


def test_reading_instructions_name_the_evidence_and_keep_the_word_for_word_rule():
    assert "evidence named in the rule card" in auditor.ENGINE
    assert "copied from the excerpts exactly" not in auditor.ENGINE
    assert "filing evidence in this prompt" not in auditor.ENGINE
    card = auditor.card_text("reading")
    assert "Item 2 MD&A" in card and "word for word" in card
    assert "not_found" in card


@pytest.mark.skipif(not WMT_10Q.exists(), reason="local WMT archive is not on this machine")
def test_wmt_run_2146_reading_prompt_now_carries_all_six_facts(monkeypatch):
    text = _archive_text(WMT_10Q)
    annual = {"text": _archive_text(WMT_10K), "label": "10-K 2026-01-31", "filing": "0000104169-26-000055"} if WMT_10K.exists() else None
    assert filing.quote_in(text, U1_QUOTE)
    for sentence in WMT_FACTS.values():
        assert sentence in text
    old, terms = _old_reading_prompt(WMT_ITEMS, text, annual)
    assert len(terms) > 60
    assert sum(_delivered(old, WMT_FACTS).values()) == 0
    prompt = _prompt(monkeypatch, "reading", WMT_ITEMS, text, annual)
    got = _delivered(prompt, WMT_FACTS)
    assert got == {name: True for name in WMT_FACTS}, got
    assert "FILING MD&A:" in prompt
    mda = prompt.split("FILING MD&A:\n", 1)[1]
    assert "Consolidated Results of Operations" in mda and "Sam's Club U.S. Segment" in mda
    # the two margin sentences keep different scope headings in the MD&A body
    cons = mda.index("Gross profit rate increased 28 and 44 basis points")
    sams = mda.index("Gross profit rate decreased 110 and 31 basis points")
    assert mda.rfind("Consolidated Results of Operations", 0, cons) > mda.rfind("Sam's Club U.S. Segment", 0, cons)
    assert mda.rfind("Sam's Club U.S. Segment", 0, sams) > mda.rfind("Consolidated Results of Operations", 0, sams)


@pytest.mark.skipif(not MU_10Q.exists(), reason="local MU archive is not on this machine")
def test_mu_run_2148_reading_prompt_carries_mda_facts_the_old_selection_missed(monkeypatch):
    text = _archive_text(MU_10Q)
    for sentence in MU_FACTS.values():
        assert sentence in text
    old, _ = _old_reading_prompt(MU_ITEMS, text)
    prompt = _prompt(monkeypatch, "reading", MU_ITEMS, text)
    assert "FILING MD&A:" in prompt
    new = _delivered(prompt, MU_FACTS)
    assert all(new.values()), new
    assert sum(_delivered(old, MU_FACTS).values()) < sum(new.values())
