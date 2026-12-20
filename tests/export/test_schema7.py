"""Closed schema-7 producer contract, shared synthetic fixtures and optional archive replay. No network or AI."""
import copy
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess

import pytest

from agents.analysis import card, comparison, measures
from shared.export import allowlist, company
from shared.sec.facts import Facts
from tests.analysis.test_comparison import filings

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/schema7.json"


def sample():
    return json.loads(FIXTURE.read_text())


def finance(doc):
    return doc["cards"][0]["analysis"]["financials"]


def val(doc):
    return finance(doc)["valuation"]


def comp(doc):
    return doc["cards"][0]["analysis"]["comparison"]


def node_accepts(doc):
    root = os.environ.get("DECISION_DESK_DIR")
    if not root:
        return None
    reader = (Path(root).resolve() / "site/agents/temel.js").as_uri()
    script = f"import {{kartDosyasi}} from {json.dumps(reader)};" + (
        'import {readFileSync} from "node:fs"; console.log(kartDosyasi(JSON.parse(readFileSync(0))) ? "ACCEPT" : "REJECT");')
    result = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(doc),
                            capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.strip() in ("ACCEPT", "REJECT"), result.stderr
    return result.stdout.strip() == "ACCEPT"


def test_shared_schema7_fixture_matches_both_validators():
    doc = sample()
    allowlist.check_cards(doc)
    before = copy.deepcopy(doc)
    allowlist.check_cards(doc)
    assert doc == before  # validation must not mutate a record
    if root := os.environ.get("DECISION_DESK_DIR"):
        root = Path(root).resolve()
        assert json.loads((root / "araclar/fixtures/schema7.json").read_text()) == doc
        assert node_accepts(doc) is True


@pytest.mark.parametrize("bad", [
    lambda d: val(d)["peg_basis"].update(growth_used=.25),
    lambda d: val(d)["peg_basis"].update(growth_raw=True),
    lambda d: val(d)["peg_basis"].update(end="2026-02-30"),
    lambda d: val(d)["peg_basis"].update(start="2027-01-01"),
    lambda d: val(d)["peg_basis"].update(private_note="secret"),
    lambda d: val(d).update(peg_reason="missing_eps"),
    lambda d: val(d).update(peg_reason="free text"),
    lambda d: val(d)["fcf_window"].update(latest_basis="annual"),
    lambda d: val(d)["fcf_window"].update(latest_end="2027-01-31"),
    lambda d: val(d)["fcf_window"].update(years=["2023-01-31", "2025-01-31", "2026-01-31"]),
    lambda d: val(d)["fcf_window"].update(years=[]),
    lambda d: val(d)["fcf_window"].update(in_portfolio=True),
    lambda d: comp(d)["ttm"]["missing_reasons"].update(gross_margin="missing_input"),
    lambda d: comp(d)["ttm"]["missing_reasons"].update(private_note="missing_input"),
    lambda d: comp(d)["ttm"].update(missing_reasons={"fcf_margin":"free text"}),
    lambda d: comp(d)["growth"][1].update(missing_reasons=None),
    lambda d: d.update(schema=6),
    lambda d: d.update(schema=8),
])
def test_schema7_bad_metadata_rejected(bad):
    doc = sample()
    bad(doc)
    with pytest.raises(allowlist.ExportError):
        allowlist.check_cards(doc)
    if os.environ.get("DECISION_DESK_DIR"):
        assert node_accepts(doc) is False


def test_legacy_value_stays_but_metadata_is_unknown():
    data = {"source": {"period_end": "2026-10-31"}, "price": {"peg": 2.61, "pe": 46.19,
            "fcf_yield": .0118, "fcf_yield_latest": .0117}}
    old = company.project(data, None, True, set(), schema=6)
    new = company.project(data, None, True, set(), schema=7)
    assert new["valuation"] == {**old["valuation"], "peg_basis": None, "peg_reason": None, "fcf_window": None}
    assert new["ratios"] == old["ratios"]
    company.validate(new, True, 7)
    data["price"]["fcf_window"] = {"latest_basis": "fy", "latest_end": "2026-01-31",
        "years": ["2024-01-31", "2025-01-31", "2026-01-31"], "private_note": "never exported"}
    new = company.project(data, None, True, set(), schema=7)
    assert new["valuation"]["fcf_window"] == {k:v for k,v in data["price"]["fcf_window"].items() if k != "private_note"}
    company.validate(new, True, 7)


def test_peg_cap_and_period_are_measured_not_inferred():
    raw = filings()
    from shared.sec.synonyms import SYNONYMS
    # On the same share basis, EPS in the last fiscal year is much larger than its start.
    tags = raw["facts"]["us-gaap"]
    for k in ("eps", "net"):
        unit = "USD/shares" if k == "eps" else "USD"
        for row in tags[SYNONYMS["us-gaap"][k][0]]["units"][unit]:
            if row["form"] == "10-K" and row["end"] == "2025-12-31":
                row["val"] *= 4
    facts = Facts(raw, quarters=False)
    r = measures.analyse(facts, "SYN", measures.Market(market_value=1000, price=100, as_of="2026-01-01"))
    b = r.price["peg_basis"]
    assert b["growth_raw"] > .25 and b["growth_used"] == .25
    assert b["start"] == "2022-12-31" and b["end"] == "2025-12-31"
    assert r.price["peg"] == pytest.approx(r.price["pe"] / 25)
    assert r.price["peg_reason"] is None
    data = card.data_block(r, {"period_end": r.last, "report": "10-K"})
    assert data["price"]["peg_basis"] == b
    assert company.project(data, None, True, set(), schema=7)["valuation"]["peg_basis"] == b


def test_growth_reasons_are_based_on_inputs_not_the_null_alone():
    rows = {"2023-01-31": {"revenue": 2, "gross": -1, "eps": -1, "shares": 10, "fcf_per_share": 2},
            "2026-01-31": {"revenue": 3, "gross": 2, "eps": 2, "shares": 10, "fcf_per_share": None,
                           "fcf": None, "ocf": 8, "capex": 2, "sbc": None}}
    g = comparison._growth(rows, "2026-01-31", 3)
    assert g["gross"] is g["eps"] is g["fcf_per_share"] is None
    assert g["missing_reasons"] == {"gross":"non_positive_base", "eps":"non_positive_base", "fcf_per_share":"missing_stock_comp"}
    assert g["revenue"] is not None and g["shares"] == 0
    p = comparison.comparison(Facts(filings({("stock_comp", "2026-06-30")})), measures.Market())
    assert p["ttm"]["missing_reasons"]["fcf_margin"] == "missing_stock_comp"
    assert p["ttm"]["missing_reasons"]["stock_comp_revenue"] == "missing_stock_comp"


# Exact public-source archive objects from WMT run 2146 and MU run 2148. Only hashes in git; read only if explicitly enabled.
ARCHIVES = {
    "WMT": ("05aff527f9a1343daa31292b3747885b9dc4dade59223c65e2e142698f9fe93b",
            "0ab1f7b07ca1c74f8d1abd6fbe426e6f7c04969063a2fd39d9a785c0e7193b94",
            "3b5e87c75c4bf24da7c6b6677ef36a1a3268c787ca3ea247fc93f2620d4c82c0"),
    "MU": ("3fa636e9b2d1c3bc9f8df30000a7423cd418b7b4d55e0dd3e6d563fda8869680",
           "438097229e507f4900d45426de0fd52652b010584c20e8834ac452c1a8ee4026",
           "92d6d5f80e81e2648a5a4714bdc212a4664d26ca8b42ef09a58acbdddd63e8bf"),
}


def archive_inputs(ticker, root):
    payload = []
    for digest in ARCHIVES[ticker]:
        raw = gzip.decompress((Path(root) / digest[:2] / (digest + ".gz")).read_bytes())
        assert hashlib.sha256(raw).hexdigest() == digest
        payload.append(json.loads(raw))
    return payload


@pytest.mark.skipif(not os.environ.get("B2_REPLAY_ARCHIVE_DIR"), reason="explicit local archive replay only")
@pytest.mark.parametrize("ticker", ["WMT", "MU"])
def test_real_archived_valuation_evidence(ticker):
    raw, subs, context = archive_inputs(ticker, os.environ["B2_REPLAY_ARCHIVE_DIR"])
    facts = Facts(raw, subs)
    market = measures.Market(**context["market"])
    r = measures.analyse(facts, ticker, market)
    r.comparison = comparison.comparison(facts, market)
    data = card.data_block(r, {"report":"10-Q", "period_end":r.last})
    f = company.project(data, None, True, set(), schema=7)
    company.validate(f, True, 7)
    company.check_comparison(r.comparison, f, 7)
    # Real numeric provenance, isolated synthetic envelope: never write this to the live export.
    fixture = sample()
    entry = fixture["cards"][0]
    entry["ticker"], entry["company"] = ticker, r.name
    review = {"stage": None, "audit": None, "moat_evidence": None, "comparison_start": None, "comparison_basis": None}
    ci = data["measures"]["capital_intensity"]
    if f["capex_change_3y_points"] is not None:
        review.update(comparison_start=ci["comparison_start"], comparison_basis=ci["comparison_basis"])
    entry["analysis"].update(financials=f, comparison=r.comparison, review=review,
                             price={"value": market.price, "as_of": market.as_of})
    fixture["cards"] = [entry]
    allowlist.check_cards(fixture)
    if os.environ.get("DECISION_DESK_DIR"):
        assert node_accepts(fixture) is True
    v = f["valuation"]
    if ticker == "WMT":
        assert v["peg_basis"]["start"] == "2023-01-31" and v["peg_basis"]["end"] == "2026-10-31"
        assert r.price["peg"] == pytest.approx(2.6109, abs=.0001)
        assert v["peg_basis"]["growth_raw"] == pytest.approx(.1769, abs=.0001)
        assert v["fcf_window"]["latest_basis"] == "fy" and v["fcf_window"]["latest_end"] == "2026-01-31"
        assert r.comparison["ttm"]["missing_reasons"]["fcf_margin"] == "missing_stock_comp"
    else:
        assert v["peg_basis"] is None and v["peg_reason"] == "non_positive_eps_base"
        assert r.price["peg"] is None
        assert v["fcf_window"]["latest_basis"] == "ttm" and v["fcf_window"]["latest_end"] == "2026-12-03"
        assert r.comparison["growth"][1]["missing_reasons"]["eps"] == "non_positive_base"


def test_schema_only_upgrade_does_not_rewrite_final_legacy_week(env):
    from shared.export import cards
    # An unchanged open week with no analysis still needs the new schema version.
    old = dict(sample(), schema=6, cards=[])
    assert cards.write(old)
    assert cards.write(dict(old, schema=7))
    assert cards.read(old["week"])["schema"] == 7
    # A finalized earlier week is immutable, even if the writer's version changes.
    frozen = dict(old, week="2026-W50", final=True)
    assert cards.write(frozen)
    original = cards.path(frozen["week"]).read_bytes()
    assert not cards.write(dict(frozen, schema=7))
    assert cards.path(frozen["week"]).read_bytes() == original
