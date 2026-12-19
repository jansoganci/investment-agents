"""Offline replays of share basis, common earnings and tax reconciliation."""
import pytest

from agents.analysis.comparison import comparison
from agents.analysis.measures import Market, analyse
from shared.sec.facts import Facts, Value, share_factor
from tests.analysis.test_comparison import filings
from tests.fixtures.loader import sec_facts, sec_submissions

SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"
BASIC = "NetIncomeLossAvailableToCommonStockholdersBasic"
DILUTED = "NetIncomeLossAvailableToCommonStockholdersDiluted"


def rows(raw, name, unit="USD"):
    return raw["facts"]["us-gaap"].setdefault(name, {"units": {unit: []}})["units"][unit]


@pytest.mark.parametrize("factor", [1.5, 2/3, 1.25, .8, 4/3])
def test_fractional_split_is_not_growth(factor):
    raw = filings()
    rows(raw, SHARES, "shares")[-1]["val"] *= factor
    rows(raw, "EarningsPerShareDiluted", "USD/shares")[-1]["val"] /= factor
    f = Facts(raw)
    market = Market(splits=[("2026-04-01", factor)], market_value=400)
    r = analyse(f, "TEST", market)
    assert r.figures["eps"][r.last].value == pytest.approx(2 / factor)
    assert r.price["eps_growth_3y"] == pytest.approx(0)
    assert r.price["peg"] is None
    assert r.measures["share_count"]["value"] == pytest.approx(0)
    for row in comparison(f, market)["growth"]:
        for key in ("shares", "eps", "fcf_per_share"):
            assert row[key] == pytest.approx(0)


def test_cursor_split_example_and_unconfirmed_positive_eps():
    raw = filings()
    rows(raw, SHARES, "shares")[-1]["val"] = 15
    rows(raw, "NetIncomeLoss")[-1]["val"] = 15
    f = Facts(raw)
    ok = analyse(f, "TEST", Market(splits=[("2026-04-01", 1.5)]))
    assert ok.figures["eps"][f.ttm_end].value == pytest.approx(25 / 15)
    for events in ([], [("2024-01-01", 1.5)], [("2026-04-01", 1.25)]):
        result = analyse(f, "TEST", Market(splits=events, market_value=400))
        assert f.ttm_end not in result.figures["eps"]
        assert result.price["peg"] is None


def test_actions_must_fit_share_counts_and_filing_dates():
    def factor(count, events):
        a = Value(100, SHARES, "10-K", "a", "2024-12-31", "2025-01-15")
        b = Value(count, SHARES, "10-Q", "b", "2025-06-30", "2025-07-15")
        return share_factor(a, b, events)
    action = [("2025-02-01", 1.5)]
    assert factor(100, action) == 1
    assert factor(300, action + [("2025-03-03", 2)]) == 3
    assert factor(130, action) is None
    assert factor(100, [("2025-02-01", 1.054)]) == 1
    assert factor(150, [("2025-02-01", 1.054)]) is None


@pytest.mark.parametrize("earnings,expected", [(12358, True), (12421, False)])
def test_ko_rounding_budget_depends_on_both_reported_inputs(earnings, expected):
    raw = filings()
    for leg in rows(raw, SHARES, "shares"):
        leg["val"] = 4313e6
    for leg in rows(raw, "NetIncomeLoss"):
        leg["val"] = earnings * 1e6
    for leg in rows(raw, "EarningsPerShareDiluted", "USD/shares"):
        leg["val"] = 2.86
    f = Facts(raw)
    shares, eps = f.trailing_per_share()
    assert shares.value == 4313e6
    if expected:
        assert eps.value == pytest.approx(12358 / 4313)
    else:
        assert eps is None


def test_small_unrounded_values_do_not_get_a_blanket_one_cent_tolerance():
    raw = filings()
    rows(raw, "EarningsPerShareDiluted", "USD/shares")[-1]["val"] = .994
    assert Facts(raw).trailing_per_share()[1] is None


def test_ge_explicit_diluted_profit_is_used_only_for_eps():
    raw = sec_facts("GE")
    # The clipped fixture omits GE's FY2025 diluted numerator (10-K, R127).
    annual = next(v for v in rows(raw, BASIC) if v["end"] == "2025-12-31" and v["form"] == "10-K"
                  and v["start"] == "2025-01-01")
    rows(raw, DILUTED).append(dict(annual, val=8701e6))
    f = Facts(raw, sec_submissions("GE"))
    r = analyse(f, "GE", Market(market_value=1e11))
    average = (1068 * 365 + (1050 - 1074) * 181) / 365
    assert r.figures["eps"][r.last].value == pytest.approx((8701 + 4273 - 4006) / average)
    assert r.price["pe"] == pytest.approx(1e5 / (8704 + 4273 - 4006))
    assert r.price["peg"] is not None


@pytest.mark.parametrize("problem", ["conflict", "disagrees"])
def test_explicit_diluted_conflict_never_falls_through_to_total_profit(problem):
    raw = filings()
    net = rows(raw, "NetIncomeLoss")[-1]
    rows(raw, DILUTED).append(dict(net, val=8))
    if problem == "conflict":
        rows(raw, DILUTED).append(dict(net))
    assert Facts(raw).trailing_per_share()[1] is None


def test_boeing_prefers_common_earnings_without_overwriting_total_profit():
    market = Market(market_value=110e9)
    for quarters in (False, True):
        f = Facts(sec_facts("BA"), sec_submissions("BA"), quarters=quarters)
        result = analyse(f, "BA", market)
        common = 1890 - 620 + 820 if quarters else 1890
        assert result.price["pe"] == pytest.approx(110000 / common)
        assert result.figures["net"][result.last].value == (common + 345) * 1e6
        if quarters:
            average = (762.3 * 365 + (789.2 - 755) * 181) / 365
            assert result.figures["eps"][result.last].value == pytest.approx(common / average)


@pytest.mark.parametrize("issue", ["missing", "conflict", "loss", "wrong_filing"])
def test_common_earnings_cannot_silently_revert_to_parent_profit(issue):
    raw = sec_facts("BA")
    values = rows(raw, BASIC)
    item = next(r for r in values if r["start"] == "2026-01-01" and r["end"] == "2026-06-30")
    if issue == "missing":
        values.remove(item)
    elif issue == "conflict":
        values.append(dict(item, val=1))
    elif issue == "loss":
        item["val"] = -4e9
    else:
        item["accn"] = "unrelated"
    r = analyse(Facts(raw), "BA", Market(market_value=110e9))
    assert r.price["pe"] is r.price["peg"] is None


def test_comparison_recovers_pretax_for_both_return_series_only():
    raw = filings(skip={("pretax", "2025-12-31")})
    before = Facts(raw)
    p = comparison(before, Market())
    for row in [p["annual"][-1], p["ttm"]]:
        assert row["capital_return"] == pytest.approx(.24)
        assert row["capital_return_tangible"] == pytest.approx(.30)
    assert before.ttm_end not in before.annual("pretax")
    assert "2025-12-31" not in before.annual("pretax")


@pytest.mark.parametrize("issue", ["different_filing", "different_start", "discontinued", "missing_tax", "minority"])
def test_disallow_unsafe_tax_reconstruction(issue):
    raw = filings(skip={("pretax", "2025-12-31")})
    tax = rows(raw, "IncomeTaxExpenseBenefit")
    if issue == "different_filing":
        tax[-1]["accn"] = "other"
    elif issue == "different_start":
        tax[-1]["start"] = "2026-01-02"
    elif issue == "discontinued":
        rows(raw, "IncomeLossFromDiscontinuedOperationsNetOfTax").append(dict(tax[-1], val=2))
    elif issue == "minority":
        rows(raw, "NetIncomeLossAttributableToNoncontrollingInterest").append(dict(tax[-1], val=2))
    else:
        tax.pop()
    row = comparison(Facts(raw), Market())["ttm"]
    assert row["capital_return"] is row["capital_return_tangible"] is None


def nine_months(annual, current, previous, ends=("2026-09-30", "2025-09-30")):
    """Minimal public statement inputs, in millions. The 2024 row anchors day counts."""
    raw = {"facts": {"us-gaap": {}}}
    for end, data in zip(("2024-12-31", "2025-12-31", *ends), ({"NetIncomeLoss": 1}, annual, current, previous)):
        for tag, value in data.items():
            unit = {SHARES: "shares", "EarningsPerShareDiluted": "USD/shares"}.get(tag, "USD")
            rows(raw, tag, unit).append(dict(start=end[:4] + "-01-01", end=end, filed=end, accn=end,
                                              form="10-K" if end.endswith("12-31") else "10-Q",
                                              val=value if unit == "USD/shares" else value * 1e6))
    return Facts(raw)


def statement(net, count, eps, basic=None, diluted=None):
    amounts = {"NetIncomeLoss": net, SHARES: count, "EarningsPerShareDiluted": eps}
    if basic is not None:
        amounts[BASIC] = basic
    if diluted is not None:
        amounts[DILUTED] = diluted
    return amounts


def test_ko_2026_q3_actual_calendar_and_rounded_eps():
    # 0001628280-26-067844, income statement. The two interim periods differ by six days.
    f = nine_months(statement(13107, 4313, 3.04), statement(12358, 4313, 2.86),
                    statement(10836, 4314, 2.51), ("2026-10-02", "2025-09-26"))
    assert f.trailing_per_share()[1].value == pytest.approx(3.3924089323)


def test_ge_2026_q3_diluted_and_basic_have_different_numerators():
    # 0000040545-26-000008 and 0000040545-26-000064, EPS notes.
    f = nine_months(statement(8704, 1068, 8.14, 8704, 8701), statement(6562, 1047, 6.27, 6562, 6562),
                    statement(6163, 1071, 5.75, 6163, 6157))
    assert f.trailing_per_share()[1].value == pytest.approx(8.6719736581)
    assert f.common_income(f.ttm_end) == 9103e6


def test_ba_2026_q3_preferred_dividends_and_diluted_priority():
    # 0001628280-26-004357 and 0001628280-26-067508. The income statement's
    # common profit is before the extra $1m allocation in the annual EPS note.
    f = nine_months(statement(2235, 762.3, 2.48, 1890), statement(-564, 790.4, -1.04, -823),
                    statement(-5985, 756.7, -8.25, -6244))
    assert f.common_income(f.ttm_end) == 7311e6
    assert f.trailing_per_share()[1].value == pytest.approx(9.2837416974)
    # If a distinct diluted numerator is supplied it overrides the proxy for EPS alone.
    f.raw[DILUTED] = {"units": {"USD": [dict(f._rows(BASIC, "USD")[0], val=1889e6)]}}
    assert f.trailing_per_share()[1].value == pytest.approx(9.2824718654)
    assert f.common_income(f.ttm_end) == 7311e6


def test_mcd_2026_q3_uses_matching_net_and_tax_legs():
    # McDonald's reports a custom pretax tag. Rounded 9M 2025 inputs differ by $1m.
    def amounts(net, tax):
        return {"NetIncomeLoss": net, "IncomeTaxExpenseBenefit": tax}
    f = nine_months(amounts(8563, 2334), amounts(6831, 1835), amounts(6399, 1740))
    assert f.comparison_pretax("2025-12-31") == 10897e6
    assert f.comparison_pretax(f.ttm_end) == 11424e6
    assert not f.annual("pretax")


def test_later_net_restatement_cannot_be_blended_with_older_eps_inputs():
    raw = filings()
    income = rows(raw, "NetIncomeLoss")
    income.append(dict(income[-1], accn="amended", filed="2026-09-01", val=25))
    f = Facts(raw)
    shares, eps = f.trailing_per_share()
    assert shares.value == 10 and eps is None


def test_inconsistent_event_does_not_leak_cached_eps_into_analysis():
    raw = filings()
    rows(raw, SHARES, "shares")[-1]["val"] = 13
    rows(raw, "EarningsPerShareDiluted", "USD/shares")[-1]["val"] = 10 / 13
    f = Facts(raw)
    assert f.ttm_end in f.annual("eps")
    market = Market(market_value=1000, splits=[("2026-04-01", 1.5)])
    r = analyse(f, "TEST", market)
    assert f.ttm_end not in r.figures["eps"]
    assert r.price["peg"] is None
    assert comparison(f, market)["growth"][0]["eps"] is None


def test_pe_uses_available_common_earnings_and_flows_through_to_peg_only():
    raw = filings()
    for row in rows(raw, "NetIncomeLoss"):
        rows(raw, BASIC).append(dict(row, val=row["val"] * .8))
    for row in rows(raw, "EarningsPerShareDiluted", "USD/shares"):
        row["val"] *= .8
    rows(raw, BASIC)[-1]["val"] += 2
    rows(raw, "EarningsPerShareDiluted", "USD/shares")[-1]["val"] += .2
    result = analyse(Facts(raw), "TEST", Market(market_value=360))
    assert result.price["pe"] == 20
    assert result.price["peg"] == pytest.approx(20 / (((18 / 16)**(365.25 / 1277) - 1) * 100))
    assert result.figures["net"][result.last].value == 20
    assert result.price["fcf_yield_latest"] == pytest.approx(30 / 360)


def test_diluted_adjustment_without_verified_common_base_does_not_create_pe():
    raw = filings()
    rows(raw, DILUTED).append(dict(rows(raw, "NetIncomeLoss")[-1], val=8))
    f = Facts(raw)
    assert f.common_income(f.ttm_end) is None


def test_misaligned_annual_and_interim_periods_cannot_supply_price_or_returns():
    raw = filings(skip={("pretax", "2025-12-31")})
    for tag in ("IncomeTaxExpenseBenefit", "NetIncomeLoss"):
        rows(raw, tag)[-1]["start"] = "2026-01-02"
    f = Facts(raw)
    assert f.common_income(f.ttm_end) is None
    assert f.comparison_pretax(f.ttm_end) is None


def test_mixed_share_units_and_peg_survive_rounded_proxy_earnings(db):
    from agents.analysis.run import _save_financials

    # MCD pattern: full counts followed by counts in millions. A later
    # proxy repeats the 2021 earnings figure at lower precision.
    raw = filings()
    for row in rows(raw, SHARES, "shares"):
        if row["end"] <= "2020-12-31":
            row["val"] *= 1e6
    net = rows(raw, "NetIncomeLoss")
    net[-1]["val"] = 12
    rows(raw, "EarningsPerShareDiluted", "USD/shares")[-1]["val"] = 1.2
    for row in net:
        row["val"] *= 1e6
    annual = next(row for row in net if row["end"] == "2021-12-31")
    annual["val"] += 1234
    net.append(dict(annual, accn="proxy", form="DEF 14A", filed="2024-04-01", val=20e6))
    facts, market = Facts(raw), Market(market_value=360e6)
    result = analyse(facts, "MCD", market)
    assert result.series["shares"] == dict.fromkeys(result.ends, 10e6)
    assert result.price["peg"] == pytest.approx((360 / 22) / (((22 / 20)**(365.25 / 1277) - 1) * 100))
    result.comparison = comparison(facts, market)
    stock = db.execute("INSERT INTO stocks (cik, ticker, company, status, in_portfolio, created_at) "
                       "VALUES ('63908', 'MCD', 'Example', 'candidate', 'no', '2026-12-16')")
    _save_financials(db, stock.lastrowid, facts, result, "2026-12-16")
    saved = db.execute("SELECT period_type, period_end, value FROM financials WHERE figure='shares' "
                       "ORDER BY period_end").fetchall()
    assert saved == [("annual", f"{y}-12-31", 10e6) for y in range(2020, 2026)] + [("ttm", "2026-06-30", 10e6)]


def test_ge_distributions_do_not_change_the_parent_share_basis():
    events = [("2021-08-02", .125), ("2023-01-04", 1.281), ("2024-04-02", 1.253)]
    f = Facts(sec_facts("GE"), sec_submissions("GE"))
    market = Market(splits=events.copy())
    result = analyse(f, "GE", market)
    assert result.measures["share_count"]["value"] == pytest.approx(1047 / 1095 - 1)
    assert result.grade == "solid"
    expected = comparison(f, Market(splits=events[:1]))
    assert all(row["shares"] is not None for row in expected["growth"])
    shares = lambda doc: [row["shares"] for row in doc["growth"]]  # noqa: E731
    assert shares(comparison(f, market)) == shares(expected)  # the spin-offs never change the share basis
    assert market.splits == events


@pytest.mark.parametrize("cik,date,ratio", [(1, "2024-04-02", 1.253), (40545, "2024-04-03", 1.253),
                                           (40545, "2024-04-02", 1.27)])
def test_distribution_is_recognised_by_the_share_counts_not_by_a_list(cik, date, ratio):
    """Yahoo's ratio and date labels may differ; the issuer's own counts show nothing was split (F-04)."""
    f = Facts(dict(sec_facts("GE"), cik=cik))
    market = Market(splits=[(date, ratio)])
    assert f.classify_events(market.splits)[date] == "distribution"
    assert analyse(f, "GE", market).measures["share_count"]["value"] is not None
