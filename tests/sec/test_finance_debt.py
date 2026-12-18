"""Balance-sheet coverage using constructed SEC-shaped rows, independent of ticker."""
import pytest

from agents.analysis.comparison import comparison
from agents.analysis.measures import Market, analyse
from shared.sec.facts import Facts
from tests.analysis.test_comparison import filings

END = "2026-06-30"


def balances(end=END, **values):
    raw = filings()
    for tag, amount in values.items():
        row = dict(form="10-Q" if end == END else "10-K", end=end, filed=end, val=amount, accn="filing")
        raw["facts"]["us-gaap"][tag] = {"units": {"USD": [row]}}
    return Facts(raw, quarters=end == END)


@pytest.mark.parametrize("end", [END, "2025-12-31"])
@pytest.mark.parametrize("fixed,cur,long,expected", [(2792, 491, 1896, 5179), (11533, 560, 2484, 14577)])
def test_micron_debt_note_in_millions_on_synthetic_periods(end, fixed, cur, long, expected):
    # Micron FY26 10-K, note on debt, accession 0000723125-26-000023. Test both FY and quarter routing.
    f = balances(end, LongTermDebt=fixed, LongTermDebtAndCapitalLeaseObligations=fixed+long,
                 DebtCurrent=cur, DebtAndCapitalLeaseObligations=expected,
                 FinanceLeaseLiabilityCurrent=cur, FinanceLeaseLiabilityNoncurrent=long,
                 FinanceLeaseLiability=cur+long, OperatingLeaseLiability=999, AccountsPayableCurrent=700)
    d = f.debt()[end]
    assert d.value == expected and not d.disagree
    assert d.parts == {"LongTermDebtAndCapitalLeaseObligations": fixed+long, "DebtCurrent": cur}
    assert not f.debt_issues


def test_two_complete_groups_are_sufficient_even_when_lease_note_is_absent():
    d = balances(LongTermDebt=2792, LongTermDebtAndCapitalLeaseObligations=4688,
                 LongTermDebtAndCapitalLeaseObligationsCurrent=491).debt()[END]
    assert d.value == 5179 and not d.disagree


@pytest.mark.parametrize("rows", [
    dict(LongTermDebt=50, FinanceLeaseLiability=20),
    dict(LongTermDebtNoncurrent=40, LongTermDebtCurrent=10,
         FinanceLeaseLiabilityCurrent=5, FinanceLeaseLiabilityNoncurrent=15),
    dict(LongTermDebtNoncurrent=40, LongTermDebtCurrent=10, DebtCurrent=15,
         FinanceLeaseLiabilityCurrent=5, FinanceLeaseLiabilityNoncurrent=15),
    dict(LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities=70, FinanceLeaseLiability=20),
    dict(LongTermDebt=70, OperatingLeaseLiability=200),
    dict(DebtAndCapitalLeaseObligations=70, ShortTermBorrowings=15, FinanceLeaseLiability=20),
])
def test_total_flows_to_grading_and_kpi_11(rows):
    f = balances(**rows)
    r = analyse(f, "TEST", Market(splits=[]))
    assert r.debt[END].value == 70
    assert comparison(f, Market())["debt_years"] == 2  # (70 - 10 cash) / 30


@pytest.mark.parametrize("rows", [
    dict(LongTermDebt=50, FinanceLeaseLiabilityCurrent=5),
    dict(DebtAndCapitalLeaseObligations=80, LongTermDebtAndCapitalLeaseObligations=50, DebtCurrent=10),
    dict(LongTermDebt=50, FinanceLeaseLiability=25, FinanceLeaseLiabilityCurrent=5,
         FinanceLeaseLiabilityNoncurrent=15),
    dict(LongTermDebt=90, LongTermDebtAndCapitalLeaseObligations=40, DebtCurrent=10),
    dict(LongTermDebt=20, LongTermDebtAndCapitalLeaseObligations=40, DebtCurrent=10, FinanceLeaseLiability=3),
    dict(LongTermDebtNoncurrent=40, DebtCurrent=10, FinanceLeaseLiability=10),
    dict(FinanceLeaseLiability=20, LongTermDebtCurrent=0),
])
def test_conflict_stays_out_of_grading_and_comparison(rows):
    f = balances(**rows)
    r = analyse(f, "TEST", Market(splits=[]))
    assert END not in r.debt and END in f.debt_issues
    assert any(x["flag"] == "data_check" and "debt unavailable" in x["detail"] for x in r.flags)
    assert r.measures["debt"]["mark"] is None
    p = comparison(f, Market())
    assert p["debt_state"] is None and p["debt_years"] is None


def test_lease_from_another_balance_date_cannot_be_added():
    f = balances(LongTermDebt=50, FinanceLeaseLiability=20)
    f.raw["FinanceLeaseLiability"]["units"]["USD"][0]["end"] = "2026-06-29"
    assert f.debt()[END].value == 50
