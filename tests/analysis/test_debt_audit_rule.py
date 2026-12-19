"""The figure auditor must use the approved lease-inclusive debt definition (WMT pilot 2145)."""

import json
from types import SimpleNamespace

import pytest

from agents.analysis.ai import figure_items
from shared import auditor
from shared.ai.fake import FakeAI
from tests.sec.test_finance_debt import END, balances

pytestmark = pytest.mark.usefixtures("db")

M = 1_000_000
WMT_ROWS = {
    "ShortTermBorrowings": 12_277 * M,
    "LongTermDebtCurrent": 3_221 * M,
    "LongTermDebtNoncurrent": 41_962 * M,
    "FinanceLeaseLiabilityCurrent": 893 * M,
    "FinanceLeaseLiabilityNoncurrent": 5_939 * M,
    "OperatingLeaseLiability": 999 * M,
}
STATEMENT = [
    "Short-term borrowings $ 12,277 $ 6,596 $ 8,401",
    "Long-term debt due within one year 3,221 3,542 3,523",
    "Finance lease obligations due within one year 893 856 842",
    "Long-term debt 41,962 34,624 34,445",
    "Long-term finance lease obligations 5,939 5,905 5,916",
    "Operating lease obligations 999 980 970",
]
TEXT = "Consolidated Balance Sheets\nJune 30, 2026 June 30, 2025\nAmounts in millions of USD\n" + "\n".join(STATEMENT)


def debt_item(facts):
    r = SimpleNamespace(last=END, figures={}, liquid={}, debt=facts.debt(), currency="USD")
    return next(i for i in figure_items(r) if i["id"] == "debt")


def test_one_debt_rule_is_used_by_the_figure_prompt_and_item():
    rule = auditor.debt_rule()
    assert rule in auditor.card_text("figure")
    assert rule not in auditor.card_text("reading")
    assert "finance (capital) lease liabilities, each exactly once" in rule
    assert "Exclude operating leases" in rule
    assert "already includes them" in rule
    assert "does not authorize a pass without evidence" in rule
    assert "Debt = long-term debt + its current portion + short-term borrowings" not in auditor.card_text("figure")
    item = debt_item(balances(**WMT_ROWS))
    assert item["note"] == rule
    assert "finance lease" in item["terms"]
    assert "64,292,000,000" in item["claim"]
    assert "in USD" in item["claim"]
    assert "OperatingLeaseLiability" not in item["claim"]
    assert set(item["values"]) == {64_292 * M, *(amount for tag, amount in WMT_ROWS.items() if tag != "OperatingLeaseLiability")}


def test_inclusive_balance_is_not_added_to_separate_finance_or_operating_leases():
    item = debt_item(balances(DebtAndCapitalLeaseObligations=70 * M,
                              FinanceLeaseLiability=20 * M,
                              OperatingLeaseLiability=100 * M))
    assert "70,000,000" in item["claim"]
    assert "FinanceLeaseLiability" not in item["claim"]
    assert "OperatingLeaseLiability" not in item["claim"]
    assert set(item["values"]) == {70 * M}
    assert item["note"] == auditor.debt_rule()


@pytest.mark.parametrize("valid_quote", [True, False])
def test_actual_auditor_request_carries_rule_and_evidence_without_bypassing_quote_guard(monkeypatch, valid_quote):
    item = debt_item(balances(**WMT_ROWS))

    def handler(job, system, prompt):
        assert job == "auditor" and auditor.debt_rule() in system
        payload = json.loads(prompt.split("\n\nFILING ")[0])["items"][0]
        assert payload["note"] == auditor.debt_rule()
        assert "FinanceLeaseLiabilityCurrent 893,000,000" in payload["claim"]
        assert "FinanceLeaseLiabilityNoncurrent 5,939,000,000" in payload["claim"]
        rows = prompt.split("FILING ROWS THAT PRINT OUR FIGURES:\n")[1].split("\n\nFILING EXCERPTS:")[0]
        assert all(row in rows for row in STATEMENT[:5])
        quote = " | ".join(STATEMENT[:5]) if valid_quote else "An invented financing liability of 64,292 million."
        return [{"id": "debt", "verdict": "pass", "quote": quote, "reason": "five reconciled debt rows"}]

    FakeAI(handler).install(monkeypatch)
    result = auditor.audit("figure", [item], TEXT)
    assert result.result == ("pass" if valid_quote else "not_found")
