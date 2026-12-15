"""Agent 3's numbers on saved SEC data (tests/fixtures/sec). Golden set: BAGLAM.md section 9."""

import copy

import pytest

from agents.analysis.measures import Market, analyse, verdicts
from shared.sec.facts import Facts
from tests.fixtures.loader import sec_facts, sec_submissions

GOLDEN = {  # ticker: (grade, lynch_type) — BAGLAM.md section 9, after the reviews (10/10)
    "KO": ("mid", "slow_grower"), "NVDA": ("solid", "cyclical"), "NKE": ("mid", "slow_grower"),
    "SBUX": ("mid", "slow_grower"), "PFE": ("weak", "slow_grower"), "INTC": ("weak", "cyclical"),
    "BA": ("weak", "cyclical"), "SNAP": ("weak", "unprofitable"), "DOW": ("weak", "cyclical"),
    "RIVN": ("weak", "unprofitable"),
}
# split history as Yahoo lists it (only the splits inside the years looked at matter)
SPLITS = {"NVDA": [("2021-07-20", 4.0), ("2024-06-10", 10.0)]}


def run(ticker, quarters=False, splits=None, **market):
    f = Facts(sec_facts(ticker), sec_submissions(ticker), quarters=quarters)
    return analyse(f, ticker, Market(splits=SPLITS.get(ticker, []) if splits is None else splits, **market))


@pytest.mark.parametrize("ticker", GOLDEN)
def test_golden_set_on_the_annual_reports(ticker):
    r = run(ticker)
    assert (r.grade, r.lynch_type) == GOLDEN[ticker]


# With the last 4 quarters in place of the last annual report (decision 2026-10-05). A grade that differs from the golden
# set must be explained by the new filing: Coca-Cola's TTM to 2026-04-03 leaves the 2025 fairlife one-off out, so free cash
# covers the dividends over 5 years again (BAGLAM.md section 9: "back to solid once the one-offs leave the window").
TTM_GRADE = {t: g for t, (g, _) in GOLDEN.items()} | {"KO": "solid"}


@pytest.mark.parametrize("ticker", GOLDEN)
def test_golden_set_with_the_last_four_quarters(ticker):
    r = run(ticker, quarters=True)
    assert r.grade == TTM_GRADE[ticker]


def test_ttm_replaces_the_overlapping_annual_report():
    r = run("KO", quarters=True)
    assert r.ends[-2:] == ["2024-12-31", "2026-04-03"]  # 2025 annual is not counted next to the TTM
    assert r.measures["dividend_cover"]["mark"] == "good"


def test_coca_cola_flags_and_borderline():
    r = run("KO")
    kinds = {f["flag"] for f in r.flags}
    assert {"one_off", "borderline"} <= kinds
    assert r.measures["capital_return"]["value"] == pytest.approx(0.1465, abs=0.001)  # with the marketable securities
    assert r.measures["dividend_cover"]["mark"] == "weak"  # the one-offs push dividend cover 2% short


def test_nvidia_liquid_drop_is_a_data_check():
    assert any(f["flag"] == "data_check" and "liquid" in f["detail"] for f in run("NVDA").flags)


def test_palantir_with_no_debt_is_not_asked_and_the_debt_measures_are_good():
    # real data to 2026-06-30: no debt line since 2021, a fee on an unused 500 m $ credit line (roadmap: "A company with no debt")
    r = run("PLTR", quarters=True)
    assert r.measures["debt"]["mark"] == "good" and r.measures["debt_years"]["mark"] == "good"
    assert not [f for f in r.flags if f["flag"] == "data_check"]
    assert r.missing == []
    assert any(n.startswith("debt_free:") and "TTM 2026-06-30" in n for n in r.notes)
    assert (r.grade, r.lynch_type) == ("mid", "cyclical")  # cyclical: loss years 2020-2022 and profit years since (known limit)


def test_nvidia_july_2026_liquid_assets_include_the_new_securities_name():
    r = run("NVDA", quarters=True)
    assert r.liquid[r.ends[-1]].value == pytest.approx(56.586e9, rel=1e-4)
    assert not any(f["flag"] == "data_check" and "liquid" in f["detail"] for f in r.flags)
    assert any("debt 8.5 → 33.4 bn" in f["detail"] for f in r.flags)  # the 25 bn $ bond of June 2026 is still flagged to check


def test_nvidia_split_adjusted_only_when_yahoo_confirms():
    ok = run("NVDA").measures["share_count"]
    assert ok["value"] == pytest.approx(-0.023, abs=0.001) and "×10 adjusted" in ok["note"]
    r = run("NVDA", splits=[])
    assert r.measures["share_count"]["value"] is None
    assert any(f["flag"] == "data_check" and "share-count" in f["detail"] for f in r.flags)
    assert run("NVDA", splits=None).measures["share_count"]["value"] is not None  # SPLITS default


def _reverse_split_ge():
    """GE's real figures, with the share counts before 2022 made 8 times larger: what SEC shows when a 1:8 reverse split
    is not restated (GE's own 2021 reverse split is already restated in SEC's data)."""
    raw = copy.deepcopy(sec_facts("GE"))
    for r in raw["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"]["units"]["shares"]:
        if r["end"] < "2021-06-30":
            r["val"] *= 8
    return Facts(raw, sec_submissions("GE"), quarters=False)


def test_a_reverse_split_is_adjusted_only_when_yahoo_confirms():
    f = _reverse_split_ge()
    ok = analyse(f, "GE", Market(splits=[("2021-08-02", 0.125)])).measures["share_count"]
    assert ok["value"] == pytest.approx(-0.025, abs=0.002) and "×0.125 adjusted" in ok["note"]
    bad = analyse(_reverse_split_ge(), "GE", Market(splits=[]))
    assert bad.measures["share_count"]["value"] is None


def test_spin_off_ratios_are_not_splits():
    # Yahoo lists spin-offs as odd ratios (Pfizer ×1.054); they never confirm a split
    f = _reverse_split_ge()
    assert analyse(f, "GE", Market(splits=[("2021-08-02", 1.054)])).measures["share_count"]["value"] is None


def test_the_ipo_year_is_skipped():
    assert run("RIVN").measures["share_count"]["note"].startswith("2022→")


def test_novo_nordisk_ifrs_annual():
    r = run("NVO")
    assert (r.taxonomy, r.currency, r.ttm) == ("ifrs-full", "DKK", False)
    assert (r.lynch_type, r.grade) == ("fast_grower", "mid")
    assert r.measures["margin_stability"]["mark"] == "weak"


def test_novo_nordisk_price_line_converts_dkk():
    fx, mv = 0.15, 300e9  # DKK → USD and a market value in USD
    r = run("NVO", market_value=mv, fx=fx)
    net = r.figures["net"][r.last].value
    assert r.price["pe"] == pytest.approx(mv / (net * fx))
    fcf3 = r.free_cash["average_3y"]
    assert r.price["fcf_yield"] == pytest.approx(fcf3 * fx / mv)


def test_no_market_value_means_no_price_line():
    p = run("KO").price
    assert p["pe"] is None and p["peg"] is None and p["fcf_yield"] is None


def test_peg_growth_is_capped_at_25_percent():
    r = run("NVDA", market_value=4.0e12)
    assert r.price["eps_growth_3y"] > 0.25
    assert r.price["peg"] == pytest.approx(r.price["pe"] / 25)
    assert verdicts(r.price)["fcf_yield"] in ("attractive", "fair", "expensive")


def test_a_bank_is_out_of_scope():
    r = run("JPM")
    assert (r.out_of_scope, r.grade, r.lynch_type, r.measures) == ("bank", "unclear", None, {})


def test_no_revenue_in_three_years_is_pre_revenue():
    raw = copy.deepcopy(sec_facts("RIVN"))
    for name in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"):
        raw["facts"]["us-gaap"].pop(name, None)
    r = analyse(Facts(raw, sec_submissions("RIVN"), quarters=False), "RIVN", Market(splits=[]))
    assert (r.out_of_scope, r.grade) == ("pre_revenue", "unclear")
    assert {m["figure"] for m in r.missing} == {"revenue"}  # the ledger catches a missing name


def test_missing_is_not_zero():
    r = run("SNAP")
    assert r.measures["cash_conversion"]["value"] is None  # net profit ≤ 0: not computed, not 0
    assert run("RIVN").measures["dividend_cover"]["mark"] is None  # no dividend figure: not computed, not "weak"


def test_sector_from_the_sic_code():
    assert run("NKE").sector == "Consumer Discretionary"
    assert run("KO").sector == "Consumer Staples"
    assert run("DOW").sector == "Materials"


def test_a_ticker_with_a_finance_arm_gets_one_warning_and_no_other_change(monkeypatch):
    # roadmap rule 49: a maker with its own lending arm (Deere, Caterpillar, Ford …); the card says so, nothing is recomputed
    from shared import config
    base = run("KO")
    assert not [f for f in base.flags if f["flag"] == "finance_arm"]       # KO is not on the list
    settings = dict(config.settings(), finance_arm=["ko"])                  # case does not matter
    monkeypatch.setattr(config, "settings", lambda: settings)
    r = run("KO")
    arm = [f for f in r.flags if f["flag"] == "finance_arm"]
    assert len(arm) == 1 and "finance arm" in arm[0]["detail"]
    assert (r.grade, r.lynch_type) == (base.grade, base.lynch_type)
    assert {k: m["value"] for k, m in r.measures.items()} == {k: m["value"] for k, m in base.measures.items()}


def test_the_default_finance_arm_list_names_the_big_makers():
    from shared import config
    assert {"DE", "CAT", "F", "GM"} <= {str(t).upper() for t in config.settings()["finance_arm"]}


def test_an_approximate_operating_profit_is_not_asked_a_missing_one_is():
    # 2026-11-01: the Sunday summary asked me for SLB's 2024 operating income although the card had it as "approximate".
    # Dow reports no operating line; the approximation (pre-tax − interest income + interest expense) covers every year. Take
    # its interest income out of the last 4 quarters: that period has no value and is asked; the other years are not.
    raw = copy.deepcopy(sec_facts("DOW"))
    f0 = Facts(copy.deepcopy(raw), sec_submissions("DOW"))
    rows = raw["facts"]["us-gaap"]["InterestIncomeOther"]["units"]["USD"]
    raw["facts"]["us-gaap"]["InterestIncomeOther"]["units"]["USD"] = [r for r in rows if r["end"] != f0.ttm_end]
    f = Facts(raw, sec_submissions("DOW"))
    r = analyse(f, "DOW", Market())
    asked = {m["year"] for m in r.missing if m["figure"] == "operating"}
    assert asked == {f.year_label(f.ttm_end)}
    full = analyse(Facts(sec_facts("DOW"), sec_submissions("DOW")), "DOW", Market())
    assert not [m for m in full.missing if m["figure"] == "operating"]      # nothing is asked when every year is covered


# --- A4 capital intensity (roadmap 10.6, rule 56) ----------------------------------------------------------------------------

def _ko_capex_times(k):
    """KO with its latest annual capital spending multiplied by k (2.11 → 8.44 bn at k = 4: 4.4% → 17.6% of revenue)."""
    raw = copy.deepcopy(sec_facts("KO"))
    f0 = Facts(copy.deepcopy(raw), sec_submissions("KO"), quarters=False)
    for row in raw["facts"]["us-gaap"]["PaymentsToAcquirePropertyPlantAndEquipment"]["units"]["USD"]:
        if row["end"] == f0.ends[-1]:
            row["val"] *= k
    return analyse(Facts(raw, sec_submissions("KO"), quarters=False), "KO", Market(splits=[]))


def test_capital_intensity_is_capex_over_revenue_with_its_3_year_direction():
    ci = run("KO").measures["capital_intensity"]
    assert ci["value"] == pytest.approx(2.11 / 47.94, abs=0.001)
    assert ci["since"] == "2022" and ci["change_3y"] == pytest.approx(1.0, abs=0.1)
    assert "÷ operating cash 29%" in ci["note"]
    assert ci["mark"] is None and ci["decisive"] is False and ci["info_only"] is True


def test_capital_intensity_never_raises_a_flag_on_the_golden_set():
    for t in GOLDEN:  # Intel and Rivian fell; none rose 5 points
        assert not [f for f in run(t).flags if f["flag"] == "capex_rising"]


def test_a_5_point_rise_raises_capex_rising():
    r = _ko_capex_times(4)
    ci = r.measures["capital_intensity"]
    assert ci["change_3y"] > 5
    flag = next(f for f in r.flags if f["flag"] == "capex_rising")
    assert "3.5% → 17.6%" in flag["detail"] and "since 2022" in flag["detail"]


def test_capital_intensity_never_changes_the_grade(monkeypatch):
    from agents.analysis import measures
    before = run("KO")
    monkeypatch.setattr(measures, "CAPEX_RISE_POINTS", -100)  # the flag is raised on KO's own figures
    after = run("KO")
    assert any(f["flag"] == "capex_rising" for f in after.flags)
    assert (after.grade, after.lynch_type) == (before.grade, before.lynch_type)
    assert "capital_intensity" not in [n for n, m in after.measures.items() if m["decisive"]]


def test_capital_intensity_without_capex_is_not_computed_not_zero():
    from agents.analysis.measures import capital_intensity
    ci = capital_intensity(["2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"], {"2025-12-31": 100.0}, {}, {}, {})
    assert ci["value"] is None and ci["change_3y"] is None and "capital spending not found (2025)" in ci["note"]
    short = capital_intensity(["2024-12-31", "2025-12-31"], {"2025-12-31": 100.0}, {"2025-12-31": 10.0}, {}, {})
    assert short["value"] == pytest.approx(0.10) and short["change_3y"] is None and "no 3-year direction" in short["note"]


def test_tangible_return_takes_goodwill_and_intangibles_out_of_the_capital():
    from agents.analysis.measures import tangible_return
    Y = ["2021-12-31", "2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"]
    one = lambda v: {e: v for e in Y}
    args = dict(op=one(10.0), pretax=one(10.0), tax=one(2.0), assets=one(150.0), cur_liab=one(20.0), liquid=one(30.0))
    plain = tangible_return(Y, *args.values(), {}, {}, {}, {})
    assert plain["value"] == pytest.approx(10 * 0.8 / 100) and "no goodwill or intangibles reported" in plain["note"]
    t = tangible_return(Y, *args.values(), one(40.0), {}, one(10.0), one(10.0))    # parts added when no total line
    assert t["value"] == pytest.approx(10 * 0.8 / 40)
    assert "taken out of the capital" in t["note"]
    assert t["mark"] is None and t["info_only"] is True and t["decisive"] is False
    total = tangible_return(Y, *args.values(), one(40.0), one(25.0), one(10.0), one(10.0))   # the total line wins
    assert total["value"] == pytest.approx(10 * 0.8 / 35)
    gone = tangible_return(Y, *args.values(), one(90.0), one(20.0), {}, {})
    assert gone["value"] is None and "tangible capital ≤ 0" in gone["note"]


def test_tangible_return_never_changes_the_grade_and_is_on_the_card():
    r = run("KO")
    m = r.measures["capital_return_tangible"]
    assert m["value"] is not None and m["mark"] is None
    assert "capital_return_tangible" not in [n for n, x in r.measures.items() if x["decisive"]]


def test_fcf_yield_thresholds_follow_the_us_10y():
    # C1: attractive ≥ 10Y + 1 point, fair ≥ 10Y − 2 points; 5% / 2% without a 10Y figure
    assert verdicts({"fcf_yield": 0.045})["fcf_yield"] == "fair"
    assert verdicts({"fcf_yield": 0.045, "ten_year": 0.03})["fcf_yield"] == "attractive"
    assert verdicts({"fcf_yield": 0.045, "ten_year": 0.042})["fcf_yield"] == "fair"
    assert verdicts({"fcf_yield": 0.015, "ten_year": 0.042})["fcf_yield"] == "expensive"
    assert verdicts({"fcf_yield": 0.025, "ten_year": 0.042})["fcf_yield"] == "fair"


def test_the_10y_reaches_the_price_line_and_the_grade_does_not_move():
    plain = run("KO", market_value=3.0e11)
    tied = run("KO", market_value=3.0e11, ten_year=0.045, ten_year_as_of="2026-12-11")
    assert tied.price["ten_year"] == 0.045 and tied.price["ten_year_as_of"] == "2026-12-11"
    assert (tied.grade, tied.measures) == (plain.grade, plain.measures)


def _quarterly_intensity(missing=False):
    # Three years separate the two September TTM ends. June is a different period.
    raw = {}
    for tag, annual, ytd in [
        ("Revenues", [190000, 211915, 240000, 260000, 331839], [50122, 56517, 77673, 92279]),
        ("PaymentsToAcquirePropertyPlantAndEquipment", [21000, 28107, 44000, 64000, 115948], [6283, 9917, 19394, 39367]),
    ]:
        rows = [dict(form="10-K", start=f"{y-1}-07-01", end=f"{y}-06-30", filed=f"{y}-07-25", val=v)
                for y, v in enumerate(annual, 2022)]
        rows.extend(dict(form="10-Q", start=f"{y}-07-01", end=f"{y}-09-30", filed=f"{y}-10-25", val=v)
                    for y, v in zip([2022, 2023, 2025, 2026], ytd) if not (missing and y == 2022))
        raw[tag] = {"units": {"USD": rows}}
    facts = Facts({"facts": {"us-gaap": raw}})
    return analyse(facts, "TEST", Market(splits=[]))


def test_three_year_change_uses_the_same_quarter_and_excludes_overlap():
    r = _quarterly_intensity()
    ci = r.measures["capital_intensity"]
    assert (ci["comparison_start"], ci["comparison_end"], ci["comparison_basis"]) == ("2023-09-30", "2026-09-30", "ttm")
    assert ci["value_3y_ago"] == pytest.approx(31741/218310)
    assert ci["change_3y"] == pytest.approx((135921/346445 - 31741/218310)*100)
    assert any(f["flag"] == "capex_rising" for f in r.flags)
    assert "2023-09-30" not in r.ends


def test_missing_comparable_ytd_never_falls_back_to_june_or_zero():
    r = _quarterly_intensity(missing=True)
    ci = r.measures["capital_intensity"]
    assert ci["value"] == pytest.approx(135921/346445) and ci["change_3y"] is None
    assert not any(f["flag"] == "capex_rising" for f in r.flags)


def test_calendar_gaps_and_leap_days():
    from shared.sec.facts import matched_year
    assert matched_year("2024-02-29", 3, ["2021-02-28"]) == "2021-02-28"
    assert matched_year("2026-09-26", 3, ["2023-09-30"]) == "2023-09-30"
    assert matched_year("2026-09-30", 3, ["2023-06-30", "2022-09-30"]) is None
