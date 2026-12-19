# 2026-12-19 | Yahoo final fixes

**Merged to `main`, not deployed, not run on production data** | Branch `claude/yahoo-final-fixes` (Decision Desk reader merged first: four Turkish texts for the new reason codes).

- `python -m shared.prices.corrections` runs (it crashed before). `--dry` writes nothing and does not upgrade the database (an old one gets a clear message). A session that has not closed is never corrected.
- The share count must be dated on or before the price day, else no ratios (`shares_after_price`).
- A split or unverified event after the count's date withholds the ratios (`shares_before_split`); Yahoo's quote cannot switch this off. Distributions of other shares do not.
- A price or rate without a currency is not treated as dollars (`price_currency_unknown`, `fx_currency_unknown`). NVO's 1:1 ADR ratio is verified against the 20-F.
- Saved MU, NVO and GE inputs give the same ratios as before. Tests: `tests/test_yahoo_final_fixes.py` (24). Evidence: the Phase 2.1 report in the audit folder.
- Next: production acceptance on the Air (backup, pull, database upgrade, dry-run review, reanalysis).

# 2026-12-19 | Yahoo data-quality fixes

**Merged to `main`, not deployed** | Branch `claude/yahoo-phase2` (merged earlier today).

- Valuation uses one session: the stored close of the latest completed day times the filed share count (SEC cover page, all classes). Yahoo's market cap is only a cross-check (5%). A foreign filer needs a confirmed ADR ratio in `settings.yaml` (`adr_ratios`, NVO set to 1: the owner confirms). FX is the latest valid rate on or before that day, at most 4 days old, with its date. Missing evidence leaves the ratios empty with a reason code.
- Free cash flow yields: latest = last four quarters (else last fiscal year); average = three consecutive completed fiscal years. Quality measures and grades keep their own average.
- Price history stays append-only. Database 18 adds `price_corrections` and the view `prices_effective`; readers use the view. Late values apply at once, provider revisions wait for a second day, large gaps and split changes wait for `python -m shared.prices.corrections --symbol X --accept`. Dry run for TRY=X, GC=F, SPY in the audit report; nothing applied.
- Corporate actions are judged by the company's own share counts (no ticker list). Distributions stop looking like splits; growth across a verified spin-off is withheld (`perimeter_change`).
- Export schema 6 adds `financials.valuation` (`as_of`, `fx_as_of`, `reasons`). Schemas 1 to 5 still validate.
- 1260 tests pass locally. Before production: backup, `git pull`, database upgrade to 18, set `adr_ratios` where needed, review the dry-run corrections, reanalyse affected companies, then export.

# 2026-12-18 | Finance lease coverage

Local checks on extracted SEC facts matched Micron's reported FY2026 and FY2027 Q1 debt. The drop from the preceding fiscal year still warrants a check. Unresolved scope leaves the debt grade and comparison duration empty. The manual debt warning now compares other annual periods and includes the tenfold boundary. No database migration or card rewrite. After deployment verify a fresh analysis on the Air before relying on an older card. Yahoo review is separate.

# 2026-12-18 | Compact company replies

**Local implementation, pending merge and Air verification** | The eight-indicator summary and saved research replace the long indicator list in `card` and confirmed `analyze`. No change to calculations, model prompts, storage or the Decision Desk export.

- Run `card MU` after updating the Air. Check the fiscal period, missing EPS growth, both debt warnings, original reasons and break conditions, and partial audit. In the Decision Desk picker choose the agent record, then Financials. Check a pre-series card such as MSFT for dated research too.
- Local coverage uses temporary data and a fake model. The recorded MU comparison and dated ratios were also checked separately. Live Hermes forwarding, multipart delivery and the private card contents remain unverified.
- The owner reported a conditional local Air audit and insufficient live evidence. The earlier RIVN manual debt warning test still fails on the base revision. The private audit reports stay on the Air.

## Earlier indicator work

- [#59](https://github.com/jansoganci/investment-agents/pull/59) introduced the 23-indicator reply. The compact format above supersedes that presentation.
- The [December 17 export](https://github.com/jansoganci/decision-desk/commit/d2a889b16529f5e8fd1f606e7d550ac0e0b44ecd) has schema 5. MU alone has a comparison series among 81 cards. The local UI shows the annual series on the agent record. Decision Desk separates its shorter name into another row. Name matching and the debt discrepancy remain open.

## Merged and tested

- [#51](https://github.com/jansoganci/investment-agents/pull/51), [#52](https://github.com/jansoganci/investment-agents/pull/52) and [#53](https://github.com/jansoganci/investment-agents/pull/53) added the comparison calculations, separate fiscal year and trailing rows, restricted export and offline reader test. Keep grading inputs separate from comparison periods.
- [#54](https://github.com/jansoganci/investment-agents/pull/54) and [#55](https://github.com/jansoganci/investment-agents/pull/55) corrected split handling, diluted earnings, rounding, common earnings for P/E and comparison returns. The saved six-company replay verified KO, GE and BA earnings, BA P/E, MCD returns and a synthetic 3-for-2 split. NVDA and MSFT held steady. The replay initially failed on MCD share history and reader field validation.
- [#56](https://github.com/jansoganci/investment-agents/pull/56) passed 402 selected offline tests. Hermes recovered all seven MCD share rows and PEG 1.8846. [Reader #75](https://github.com/jansoganci/decision-desk/pull/75) accepted six saved cards and rejected all eight extra-field cases.
- [#57](https://github.com/jansoganci/investment-agents/pull/57) resolves historical prices, dividends and splits in the exchange time zone on each date. 22 price tests and two share regressions passed. The earlier Air experiment with temporary date conversion restored GE share changes. The merged revision still needs confirmation with the saved Air inputs.

## Next session

1. Check the Air revision and compare stored event dates against saved inputs read-only. An isolated reimport retained both dates for one split. Avoid bulk reimports. No production repair or deployment was confirmed.
2. Replay GE once in isolated directories with the saved inputs on #57 or later. Expected 1/3/5-year share changes are −2.2113%, −4.6924% and −4.3014%, with trailing EPS 8.671974. Keep GE returns blank where consolidated inputs are missing. Retain missing GE trailing adjusted cash flow and NVDA five-year cash flow growth when components are absent.
3. Confirm the [Decision Desk interface](https://github.com/jansoganci/decision-desk/pull/79) on the live site after sign-in. Verify period dates, units and missing values. No need to rerun all 80 cards. Keep holdings, private notes and raw inputs out of exports.

**Repeat** | With a trusted sibling Decision Desk checkout and Node 22+, run `DECISION_DESK_DIR=../decision-desk uv run pytest -q tests/analysis/test_comparison.py tests/export/test_comparison_bridge.py`. The bridge uses temporary data and Drive directories. Without that variable it tests the Python side only.

[Calculation decisions](DECISIONS.md) · [Decision Desk handover](https://github.com/jansoganci/decision-desk/blob/main/STATUS.md)

**Docs archive (2026-12-18)** | Finished build notes and one-time prompts are in `docs/archive/`. Living rules stayed in `docs/`.

**Separate verification** | [#38](https://github.com/jansoganci/investment-agents/pull/38) and [#39](https://github.com/jansoganci/investment-agents/pull/39) merged. The Air version, scale scan, production MCD rerun, annual evidence, refreshed publication and Telegram output still need independent confirmation. Do not infer a live run from a merge.
