# Decisions

## 2026-12-19 | Yahoo final fixes (supplements the Yahoo data quality decision)

Owner approved after the independent verification. Reason: four gaps found where a wrong number could pass silently. Scope: (1) the price-correction command runs, `--dry` is read-only and refuses an old database instead of upgrading it, and a session that has not closed is never corrected, even if a row for it is stored; (2) the share count must be dated on or before the price day, else the ratios stay empty (`shares_after_price`); (3) a split or unverified event between the count's date and the price day withholds the ratios (`shares_before_split`), whatever Yahoo's quote says; a verified distribution does not; (4) a price or exchange rate without a currency is not assumed to be dollars (`price_currency_unknown`, `fx_currency_unknown`). No ticker is named. The count is never multiplied by a split ratio. Not done: historical valuation engine, new identity checks.

## 2026-12-19 | Yahoo data quality

Owner approved: keep Yahoo for prices; SEC stays primary for statements. One valuation date per card; market value = close times filed shares, never an undated Yahoo cap. FX carries its date (at most 4 days old). `prices` stays append-only with a corrections table and an effective view. Corporate actions are classified by share counts, not by ticker. Adjusted FCF yields use the latest TTM (else fiscal year) and a strict three-year average. Growth across a verified spin-off is withheld. Export schema 6 is approved. Scope: valuation metrics only; grades, Lynch types and other KPIs unchanged.

## 2026-12-18 | Finance leases in total debt

The owner approved including finance lease liabilities once. This supersedes the first-complete-group rule and the blanket lease exclusion in the roadmap. Use same-date, same-currency inclusive US GAAP balances before standalone debt, reconcile the current portion and add separate finance leases only to exclusive amounts. Exclude operating leases, payables and undiscounted future payments. An unresolved finance lease conflict leaves a gap with a data check. IFRS general lease liabilities do not identify a separate financing amount. No issuer overrides. Keep the stored card history unchanged.

## 2026-12-18 | Eight indicators and saved research in company replies

Supersedes the longer command format below. The owner approved a mobile summary for read-only `card` and confirmed `analyze`. Keep all 23 indicators in the existing comparison and export. Show three-year revenue and EPS growth, operating margin, after-tax capital return, three-year cash conversion, net debt over average adjusted FCF, P/E and latest adjusted FCF yield. Label the selected trailing or fiscal period and the price date. Do not fill gaps from grading measures.

Show the dated customer and moat assessment, evidence status, investment reasons, three break conditions, review, open warnings, saved explanations and audit results. Use Turkish headings and preserve the original answers. Reading a card requires no new model call. Keep the dated research on cards without a comparison series. Preserve long replies in numbered parts and keep operational questions on the confirmed analysis only.

## 2026-12-18 | End-to-end audit runs on the Air

The owner moved the 11-stage audit to the MacBook Air, where the production database, company cards, Hermes and the running system live. The 18 December scope stays: 11 stages, 59 control groups, 23 indicators and the Buffett checks. Eight Air checks were added for an isolated database copy, card consistency, saved answers, stored indicators, real exports, Hermes and scheduled jobs, the running code versus GitHub main, and blocked checks that can now be reopened. Documents: `docs/audit/`. The audit itself has not started. Production code, the production database and real cards stay unchanged. The finished report stays on the Air and is not committed.

## 2026-12-18 | Explain KPIs in command replies

The owner wants the agent to know which [23 Decision Desk indicators](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md) it reports. Include their names, periods, units and available values in a confirmed `analyze` reply and a read-only `card` reply. Use saved comparison figures, the dated moat assessment and dated valuation ratios. Keep missing values distinct from zero, grading measures and audit verdicts. Preserve existing warnings and direct the reader to `card TICKER` when the analysis reply is too long.

## 2026-12-16 | Exchange calendar dates

Resolve each price, dividend and split timestamp using the exchange time zone on that date. A single offset for a multi-season series shifted historical observations by a day. Keep the offset fallback for old responses without a time zone. Reject an invalid named zone. Preserve the original amounts and existing ledger. Avoid issuer-specific date exceptions and leave unavailable consolidated metrics blank.

## 2026-12-16 | Share records after the Air replay

Proxy compensation summaries can round prior profits. A DEF 14A or its amendment cannot override the financial statements used for share units. Preserve the checks on conflicting and amended financial statements.

The distributions of [GE HealthCare](https://www.sec.gov/Archives/edgar/data/40545/000119312523001157/d431727d8k.htm) and [GE Vernova](https://www.sec.gov/Archives/edgar/data/40545/000004054524000097/gevoluntaryfinancials-exve.htm) delivered shares of separate companies. Exclude only matching issuer, market date and factor from parent share calculations. Retain raw market events and the 2021 reverse split. No change to grading thresholds.

## 2026-12-16 | Common earnings and comparable shares

The owner approved six financial corrections following the second audit and the isolated Air run. This supersedes the earlier total-net-income denominator for P/E and the whole-number-only split restriction for financial analysis.

- Recognize confirmed 3 for 2, 4 for 3, 5 for 4 and 6 for 5 splits and their reverses when filing dates and counts agree. Avoid double adjustments and withhold ambiguous results.
- Reconcile diluted EPS with the same filing's diluted common income first. A common or parent profit proxy must agree with reported EPS. Allow limited rounding of million-unit inputs. Conflicting data stay unavailable.
- Use positive earnings available to current common shares for P/E. Preserve the net profit series for other measures, the PEG dates and 25% cap, and grading thresholds.
- For comparison returns only, recover missing pretax profit from matched net income and tax when the periods and accounting scope agree. Keep the original filing series and scoring independent.

## 2026-12-16 | Verify financial data before UI work

A split can make plausible per-share growth wrong. Verify source periods, diluted share units and calculations first. Validate the presentation of those numbers next. Frontend design waits for both steps. Preserve scoring and the existing valuation rules.

## 2026-12-16 | Company comparison

Select metrics with the owner one at a time before changing calculations or the export. Build the backend after selection, then have Claude Code design the UI in Decision Desk. This avoids implementing fields just because they appeared in a mockup.

[Decision Desk's decision log](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md) owns the eight approved categories and individual display choices. Record local computation and export decisions here when approved. Display approval alone does not change scoring or permit private data in exports.

Earlier analysis rules remain in the [roadmap](docs/YOL_HARITASI_v2.md).
