# Status

Last update: 2027-01-02. Status words: proposed, merged, tested, live. A merge is not a live run; confirm the Air separately.

**Next (owner's choice, 2026-12-30): the scheduled news sync to Decision Desk** ([package E](docs/RADAR_SYNC.md#scheduled-sync-package-e)). Done: first fill complete (2026-12-28), `radar.sync.enabled` **merged**
([#92](https://github.com/jansoganci/investment-agents/pull/92)), the Air on `7ccd2a6` (owner's Hermes report, 2026-12-30). Left, each on the owner's word: one sync by hand with `--verify`, then the Hermes job
(`45 7,13,20 * * *`). To check first: whether the weekly company export publishes again after its failure of 2026-12-21 (run 2197).

## Active work

News layers (2026-12-29, Radar's part changed 2026-12-30): Eye collects, Radar (no agent number) makes findable, a later Agent 5 interprets: **decided**
([DECISIONS](DECISIONS.md)); no code changed, nothing switched on. What leaves Radar is collected in the
[Agent 5 notebook](docs/INTERPRETATION_AGENT_NOTES.md). Agent 5's future
research scope is noted there, not approved.

Agent 5, first version (2026-12-30): `python -m agents.interpretation "QUESTION"` answers a question from the stored posts with sources, then interprets apart. **Written** on branch
`claude/sharp-johnson-laxz76`, no pull request, not merged. **First real question answered** on the Air from a copy (owner's report): news part good, no short answer, interpretation weak
([result](docs/INTERPRETATION_AGENT.md#first-real-trial-result-2026-12-30)). The [roadmap](docs/agent-5-roadmap.md) of nine packages is **accepted** (2027-01-02); each starts on the owner's
word. Package 1, the [offline replay](docs/AGENT5_REPLAY.md) of the coal question: **merged** into the Agent 5 branch ([#107](https://github.com/jansoganci/investment-agents/pull/107)), audited, **passed on
the Air** (owner's report, 2027-01-02): 35 of 48 known related posts in the first 100, labels provisional. Package 2, the [order of the candidates](docs/AGENT5_ORDER.md): **merged** there too
([#108](https://github.com/jansoganci/investment-agents/pull/108)), audited, **run on the Air** (owner's report, 2027-01-02): **no order passes** (best 41 of 48, 44 needed), today's order stays. The owner puts
package 7 next. Its first step 7a, the [local reranker's tool](docs/AGENT5_RERANKER.md): **merged** there too
([#109](https://github.com/jansoganci/investment-agents/pull/109)); its final independent audit passed. Step 7b-1, the [code for the real models](docs/AGENT5_RERANKER_RUNTIME.md): **written, tested with stand-ins for the
libraries, proposed** ([#110](https://github.com/jansoganci/investment-agents/pull/110)). **No package was installed, no model downloaded or run; the Air is not verified.** An independent audit
found three faults, corrected there; a second look is pending. Next, on the owner's word: the installation (7b-2).
Steps 7b-2 to 7d and packages 3 to 6, 8 and 9 are not started. [Literature](docs/AGENT5_LITERATURE.md).

Radar as a searchable archive (2026-12-30): `python -m shared.radar find` is **merged**, used by hand on the Air, **accepted by the owner and frozen**. Practice run: 86.8% found (estimate,
target 90% missed), 84.7% useful, 93.3% in the first ten ([results](docs/RADAR_SEARCH_TRIAL.md#practice-results-2026-12-30)). The eight measuring questions were not run and are kept for Agent 5, which comes later.

Decision Desk binding (2026-12-28): production Pages reads `radar-prod`, **live**; preview has no data. First news fill
**complete** (D1 read-only: 5,404 items, 78 days, sync completed 15:58 UTC); owner reports the Air on v27. Anonymous requests
are stopped by Access. The owner confirmed the screens show data (2026-12-28); no v2 data yet. This replaces the older
"incomplete" and "binding pending" lines below.

Radar v5 (2026-12-30): **parked**. Second paid trial on the same 10 posts done; targets not reached ([results](docs/RADAR_V5_TRIAL.md)). The code is
merged ([#100](https://github.com/jansoganci/investment-agents/pull/100)), used by nothing, and kept. The owner reports the Air updated to `ced5b4f`.

Worker write limit (2026-12-28): production `radar-ingest` `DAILY_WRITE_LIMIT` = 50,000, **live** (version `eff8ccbd`;
code, other bindings and Access unchanged, read back through the API; subsequent authenticated news sync completed at 40,995 rows charged). The Air's own caps in
`settings.yaml` (20,000 news, 12,000 enrichment) are unchanged.

Radar forecast filter (2026-12-28): **proposed** ([#94](https://github.com/jansoganci/investment-agents/pull/94)), tested, not
on the Air. Adjectives such as "koklaşabilir" and "yenilenebilir" no longer count as forecast wording: an owner-approved bug
fix to the frozen linguistic rules. The effect on the 30 evaluated articles is not measured.

Radar `extract.v4` (2026-12-28): **proposed** ([#91](https://github.com/jansoganci/investment-agents/pull/91),
[design](docs/RADAR_EXTRACT_V4.md)), not merged, not on the Air, no model call, switches off; adds database step 27. The two
decisions on subtypes and document-wide linking are in (`DECISIONS.md`). Tested on made-up posts only: real accuracy is **not
measured**. Decision Desk must read the new scope codes before v4 data is synced: [decision-desk#99](https://github.com/jansoganci/decision-desk/pull/99), **merged** (owner reviewed, 2026-12-28). Comparison lengths (day to year) are kept apart; their Decision
Desk labels are [decision-desk#100](https://github.com/jansoganci/decision-desk/pull/100), open, not merged.
Next: independent review; then, only on the owner's word, an evaluation on at least 30 unseen articles.

Radar trial scripts (2026-12-28): **proposed**, in `research_prototypes/radar/`, imported by nothing. `compare_fields` replays
stored answers with fields derived by code; `deepseek_trial` makes one measured DeepSeek call over five articles on a
throwaway copy, at most $0.30 in the worst case, booked in a record of its own (`~/radar-trials/spend.jsonl`), not in the
system's database. First paid trial (owner, on the Air, five articles): **0 of 5 usable**, the answer was cut at 64,000 tokens, 59,198 of them
thinking; 209 s, $0.04 by balance. Second (same articles, `--no-thinking`): **3 of 5 usable**, 10,997 output tokens, 26 s, $0.015
at list price. The other two broke the schema only by `role: "context"`, three times. The trial script now reads that as "only
named" (no signal), and `--replay` reads a kept answer again for free; production code is unchanged. Found on the way: the `api`
executor does not send the JSON schema and does not record cached and thinking tokens. Next: the owner replays the second answer.

`radar.v2` integration (2026-12-28): **merged** ([#89](https://github.com/jansoganci/investment-agents/pull/89)). Cloud side
**live, sending off**: migration 0002 applied to `radar-prod` (`radar.v1` data unchanged) and the combined Worker deployed
([record](docs/RADAR_EXPORT_V2.md#production-record-2026-12-28)); anonymous requests get 401. Hermes verified the Air update to
`c767087` (database step 26) and authenticated GETs to both state endpoints (HTTP 200, schemas 1 and 2).
The first news fill remains incomplete. No v2 data has been sent. Decision Desk binding and Radar schedules remain pending.
Next, resume the [initial news fill](docs/RADAR_SYNC.md#first-fill) before enabling v2 delivery.

Daily Radar E1a (enrichment engine, shadow mode): engine and Codex CLI executor **merged** (#81, #82). First live test on the
Air, Run #2434 (owner's report, 2026-12-28): 5 articles, 6 calls, 36 claims, 15 accepted, 21 flagged, 17 events, 2 waiting.
Deterministic quality fixes and offline replay **merged** ([#83](https://github.com/jansoganci/investment-agents/pull/83));
the owner reports the offline replay went from 15 to 19 accepted of 36; update of the Air not confirmed here. Linguistic rules
are frozen. [`extract.v3`](docs/RADAR_EXTRACT_V3.md) with [labeling](docs/radar_eval/LABELING.md) and two permanent
decisions (separate price columns; name policy, `DECISIONS.md`): **merged** ([#84](https://github.com/jansoganci/investment-agents/pull/84));
database step 25. Owner's report (2026-12-28): two Codex runs on 15 real articles; in the run of 10, all processed, 28 of 29
developments in the claims, 11 of 14 asset links supported, 7 of 10 directions right, about 2,031 tokens an article.
Preliminary and not independently checked; the failures found are what `v4` answers.
[Pipeline](docs/RADAR_ENRICHMENT.md). Owner decided: no translation (2026-12-27);
the English summary on the page is [decision-desk#97](https://github.com/jansoganci/decision-desk/pull/97).

Faster tests (2026-12-29): **merged** ([#98](https://github.com/jansoganci/investment-agents/pull/98)). `settings.yaml` is parsed once per content, tests run in parallel (`-n auto`), test rules are
in [AGENTS.md](AGENTS.md#when-to-run-which-tests). Settings values and stock results are unchanged; not on the Air.

Daily Radar P2.2 (synchronization): package A **merged** (#77). Dev is switched off (nothing deleted). Production: Cloudflare
side set up; the Air updated to `665a3d9` (database step 22) and its token reaches the receiver (owner's run, 2026-12-27).
First fill running by hand: run 1 done, 1,940 records **live**, 3,482 waiting, copies match (owner's run, 2026-12-27);
Worker CPU is over the 10 ms limit in part of the requests, so later runs use 5 per batch (approved). P2.3 [design](docs/RADAR_READ_API.md) approved; read API and daily screens
**merged** ([decision-desk#95](https://github.com/jansoganci/decision-desk/pull/95), `d1129da`) and deployed to production
by that merge (2026-12-27), with no D1 binding: the daily tabs have no data yet. Tried on made-up data only; a protected
preview is up for the owner's review; the UI design is approved. Sync and translation stay off, nothing is scheduled.
Package E **merged** ([#80](https://github.com/jansoganci/investment-agents/pull/80); deployment on the Air not confirmed here): [scheduled sync](docs/RADAR_SYNC.md#scheduled-sync-package-e)
with a bounded wait for a running Eye pass, 5 records per batch, `token_expires` 2027-12-27; with it, separate scan and sync
freshness in [decision-desk#96](https://github.com/jansoganci/decision-desk/pull/96). Next, in order: finish the first fill,
enable sync, add the Hermes job, bind D1. [What exists](docs/RADAR_SYNC.md#what-exists).

Daily Radar P2.1 (private feed, local part): merged ([#76](https://github.com/jansoganci/investment-agents/pull/76)), on the
Air since 2026-12-27 (5345 posts in the window, no Turkish sentence yet). [Plan section 8](docs/DAILY_RADAR_PLAN.md#8-p2--private-feed-approved-architecture).

P1.1 recovery: approved, independently reviewed, merged ([#74](https://github.com/jansoganci/investment-agents/pull/74)), tested and deployed at `3d611b7` (owner-provided Hermes report, 2026-12-27). First live recovery pending. Retries cut and empty articles and failed summaries, companies, tags and Inbox lines, three times at most; database step 21. Tests and limits: [plan section 7](docs/DAILY_RADAR_PLAN.md#7-p11--recovery-as-built).

P1 Eye scan audit: merged ([#73](https://github.com/jansoganci/investment-agents/pull/73)) and live; initially step 20, now step 21 (owner's report 2026-12-27, not independently checked). Acceptance of the first scheduled scan is pending. Adding `--scheduled` to Hermes needs separate approval.

Yahoo index validation: proposed fix. The 2026-12-21 03:00 price job (run 2200, ok with partial rejects) refused all five recent rows of both ^GSPC and ^IXIC because every caret-prefixed symbol was classified as a rate. Only known Treasury yield symbols now receive rate checks; other index levels use existing equity-style checks. Five focused unit tests and two isolated in-memory storage regressions passed; the ten old rejects were reproduced. Full repository suite, merge, deployment and next live run pending. No production writes.

2026-12-21 operational acceptance (owner's Hermes read-only report, not independently re-run here):
- TCMB: run 2208 ok, 21 December 51.3241, archive hash and source/use link correct, no duplicate. Reader uses TCMB from 1 September and falls back to the previous TCMB observation, never Yahoo after that boundary. Live TCMB collection accepted; actual gold/BES transaction sample not tested.
- GC=F: effective 18 December close 3677.89990234375, Sunday row rejected and no 19/20 December raw row. First newly completed trading day's close remains to be accepted.
- Export-final: export run 2195 ok; publish run 2197 failed because the Decision Desk publishing clone was on a data branch, not main. Owner/Hermes to restore clean main safely, then separately accept schema 7 before publishing.

Telegram company-card format: merged in [#70](https://github.com/jansoganci/investment-agents/pull/70) (`eeca86e`). Structured /analyze and /card response with separate tracking/thesis/audit state, valuation, warnings, saved thesis and break conditions, previous-entry comparison, audit detail and Decision Desk link; /analyze adds cost from the current run. No data or calculation changes. Hermes must forward all numbered command-output parts as printed, without AI summarization. Local focused presentation checks only; full suite and Telegram delivery acceptance pending.

WMT + MU live AI pilot, 2026-12-20: tested on the Air at `8c41e11` (A1, A2, B2, debt rule and P1–P4 deployed; schema 19). The owner ran `/analyze WMT --audit` (run 2175, entry 117, 0.1532 $) and `/analyze MU --audit` (run 2176, entry 118, 0.1738 $) through Hermes, one after the other.

- Figure audit 8/8 pass in both, debt included. Reading audit: WMT 6 pass / 2 not found, MU 4 pass / 3 not found, no fail (before A1/A2: WMT 3/8, MU 0/7). Overall result partial for both, because of the not-found items.
- Thesis check: WMT reason confirmed (status intact, verified); MU reason not confirmed, status kept at the last audited intact. The +44 / −31 bp scope mix-up did not return.
- Sources: 9 records each, hashes verified, 7 use links each. `/card WMT` and `/card MU` mark every not-found thesis claim and hide the unconfirmed MU check reason; FCF periods correct (WMT FY 2026-01-31, MU TTM 2026-12-03). AI spend December: 4.47 / 30 $.
- Fixed after the pilot: a kept check whose model proposed the same status said "Modelin önerisi (Sağlam) uygulanmadı"; it now says the status is unchanged (`shared/commands/kpis.py`, one new test).
- Open: the Telegram client view itself; Decision Desk UI work (part C) in the decision-desk repository.

Reading-audit figures (A2): merged (`c11d9dd`, fix `8c41e11`) and deployed on the Air 2026-12-20; full suite on the merge 1528 passed, 2 optional archive-replay tests skipped. The reading auditor now receives a compact OUR FIGURES block: value, unit, consolidated scope, period, method, and numerator or denominator when already stored. A missing value stays null with a known reason. A computed ratio may be checked against that block; a qualitative claim still needs a filing quote; an invented quote cannot pass. A1 evidence selection, figure audit, formulas and export are unchanged.

- Offline WMT/MU replay, no AI call: WMT keeps the grading share-count window apart from the 5-year comparison window, FCF yield on fiscal year 2026-01-31 with `fcf_ttm_incomplete`, TTM operating margin and interest cover, and debt 64,292 million with finance-lease parts. MU keeps 3-year EPS growth null and latest FCF on TTM 2026-12-03. The block is about 4,000 characters, about $0.001 extra input per reading audit. This measures delivery, not an AI verdict.
- Full suite in the isolated worktree: **1500 passed in 243.10 s**. No production write, merge, live AI run or publish.
- Quote gate tightened on the same branch: a figures header, a null line and an unrelated ratio cannot pass; a qualitative claim still needs a filing quote; a mixed claim needs both. Full suite after that fix: **1505 passed in 223.65 s**. Not merged.

Reading-audit evidence (A1): merged in PR #67 (`d969380`); deployed on the Air 2026-12-20. The reading auditor gets every claim word, the paragraph of each verified quote, and a 10-Q's Item 2 MD&A. If that section cannot be found, or the filing is a 10-K, it falls back to keyword excerpts without the old 60-word cut.

- Offline rebuild from the local archive, no AI call: WMT run 2146 evidence delivery 0/6 before, 6/6 after. The +44 bp and −31 bp sentences keep their own scope headings. MU run 2148: two MD&A facts missing before, both present after. Reading input grows by about 5–11 thousand tokens; extra input cost about $0.01 per reading audit at the DeepSeek V4 Pro input price. This measures delivery, not an AI verdict.
- Targeted tests: `tests/analysis/test_reading_evidence.py` plus the existing auditor, thesis, annual-evidence, debt and filing tests. Full suite in the isolated worktree: **1494 passed in 236.49 s**. No production write, merge, live AI run or publish.


Debt figure audit: tested on `fix/debt-auditor-finance-leases`. WMT run 2145 (code `cb85f60`, entry 104) had a false debt FAIL because the figure rule omitted the finance leases approved in DECISIONS on 2026-12-18.

- The five disclosed debt rows sum to USD 64,292 million (12,277 + 3,221 + 893 + 41,962 + 5,939); excluding the finance leases would give USD 57,460 million. Both the figure card and the debt item now use `shared/auditor/cards/debt.md`: include finance leases exactly once; exclude operating leases, undiscounted payments, payables and unclassified IFRS general lease liabilities. Reconcile inclusive balances, scope, period and currency; require evidence, not an automatic pass. The calculation and prior cards are unchanged.
- Targeted offline regression: 23 passed, including WMT amounts, overlapping inclusive balances, operating leases and quote validation. Full isolated suite: **1484 passed in 232.67 s** (no failures or skips). No production write, merge, live AI run or UI change. Recheck the real auditor in final WMT/MU acceptance after merge/deploy and the export/UI work.

Thesis check scope and unverified claims (P1–P4): merged in PR #65 (`cb85f60`) and deployed; the status safety gate was verified in WMT run 2145.

- One shared scope rule for the auditor cards, the thesis check and the drop-alert check; excerpts carry their section heading (WMT 10-Q: the four gross profit sentences come with their own segment); the thesis check's reason is audited, and an unaudited or unconfirmed check keeps the last audited status in both directions, with the raw model answer on the card; a new thesis-based sell suggestion needs a passing check even if the prior status is already broken; Telegram marks each thesis claim with its audit result and shows a check reason only when the auditor confirmed it.
- `tests/analysis/test_thesis_check_scope.py` (28; 21 of the original 24 failed on the old code in the earlier Cursor run). Targeted regression + sell question tests: 29 passed. Final isolated full suite: **1480 passed in 226.50 s** (no failures or skips). Audited recovery closes the old sell question; unaudited recovery does not. Quote validation, export scope and settings unchanged.
- Offline check against the archived WMT 10-Q (verified SHA-256): the +44 bp consolidated and −31 bp Sam's Club paragraphs carry their respective scope headings. The owner ran WMT again (run 2145, 0.12680976 USD): the reading audit included `thesis_check` (not_found), the prior status was preserved, and unverified claims were marked. This validates the gate, not the claims; the separate debt figure failure is addressed above.

WMT end-to-end production pilot, 2026-12-19: tested. The owner ran `/analyze WMT --audit` through Hermes (run 2143, code `c7264a8`, 0.1813 $); checks used a restored copy, production was not changed by them. Backups: `~/investment-agents-backups/wmt-acceptance-20261219T193507Z/` (matched DB + archive before and after, card, baseline).

- PASS: new card entry 103 appended, old DB rows and `card.md` text unchanged; 9 archive records (SEC submissions, companyfacts, two filings, Yahoo chart and quote, shares, prices snapshot, valuation inputs), hashes verified, 7 use links; offline replay from the archive reproduces the comparison, grade and price line exactly; margins, P/E and adjusted FCF yield recomputed independently from raw XBRL match; restore of the matched bundle verified; isolated schema 6 export matches the card and carries no private fields.
- Figure audit 8/8 pass; reading audit `not_found` (4 pass, 3 not found, no fail).
- Telegram FCF period: the code renders "31 Ocak 2026 mali yılı"; the real Telegram message is not checked.
- New finding: the thesis check text says gross profit rate fell 31 bp (Sam's Club segment) and calls it a contradiction of the consolidated +44 bp; it reaches the card and Telegram unaudited. The card also does not keep PEG's EPS growth (17.7%, FY Jan-2023 → TTM Oct-2026), so finding 1 of the Decision Desk audit stands. The other six audit findings are unchanged; 20 published cards still lack a valuation date.

Portfolio USD/TRY reads TCMB from 2026-09-01: merged (`79ccc46`). Combined with the GC=F work already on `main`; `uv run pytest -q` on the merge: 1451 passed. Gold, BES and BIST-in-$ use `USDTRY.TCMB` from that day; earlier days keep Yahoo `TRY=X`. A missing TCMB day carries the previous TCMB rate. After 2026-09-01 Yahoo is not a fallback. Raw `TRY=X` rows and stored `other_assets.usdtry` are unchanged.

- Read-only check of this machine's database, 2026-12-19: schema 19, `integrity_check` ok, 78 `USDTRY.TCMB` rows (2026-09-01 … 2026-12-18) match the EVDS fixture, 524 `TRY=X` rows untouched. No database write in the reader change.
- Owner report, 2026-12-19: the Hermes 08:00 TCMB job is already registered. This merge did not create a new job.

GC=F completed daily close: merged (`794ebf6`). Past corrections live in production.

- New: a US market holiday rule for GC=F (`shared/prices/us_holidays.py`, `prices.HOLIDAY_RULE`); a stored holiday bar from the nightly job is voided (`holiday_bar`). The completed-New-York-day rule and the weekend rule were already in code. `tests/test_gcf_close.py` (29).
- COMEX check: the rule days are the days with no settlement (closed, or an early halt whose trades go to the next trade date). Shortened sessions that settle (day after Thanksgiving, 24/31 December, 3 July) stay trading days: Yahoo has a bar on all 25 of them 2017–2025. 2026-11-26 had an early halt and no settlement; its trades count for Friday 2026-11-27, which is kept.
- Production, 2026-12-19 22:07: backup `pre-gcf-corrections-20261219T190707Z` first, then `corrections --symbol GC=F --range 3mo --accept` from `main`: 42 closes now equal Yahoo's final value, 9 weekend bars and 2026-11-26 voided. Raw rows kept (2560, effective 2550); nothing before 2026-10-07 touched; other symbols unchanged; `integrity_check` ok.

USD/TRY from TCMB (`shared/prices/tcmb_fx.py`, symbol `USDTRY.TCMB`): merged in [#64](https://github.com/jansoganci/investment-agents/pull/64) and the follow-up (`35ace6d`). Fetch code is on `main`.

- One real EVDS query for 1 September – 18 December: 78 days with a value. Each matches TCMB's daily table of the previous bulletin day, 77/77 with no difference. A gap longer than 10 days is filled whole.
- Follow-up: each EVDS answer goes to the source archive and is linked to the rows it produced. A day that fails a check now holds later days and is asked again on the next run, instead of being skipped for ever.
- Open: a genuine move above 5% (for example a devaluation) holds the job until a person resolves it; there is no accept command yet.
- This machine's database, read-only 2026-12-19: those 78 `USDTRY.TCMB` rows are present and match the fixture.

Local SEC/Yahoo source archive ([#63](https://github.com/jansoganci/investment-agents/pull/63)): merged (`74cf9fd`); code on the Air; production database on schema 19. Scope and rollback: [SOURCE_ARCHIVE.md](docs/SOURCE_ARCHIVE.md).

- Tests at `37435f1`, isolated worktree on the Air: full suite 1384 passed. The 17 network/localhost cases that were blocked before now pass: 9 in `tests/eye/test_http.py` and 8 in `tests/research/test_news.py`.
- Schema 19, 2026-12-19: a backup was taken first. The scheduled 19:05 alerts run applied the upgrade automatically; the planned manual migration did not run because its pre-check stopped. After the upgrade: `user_version` 19, `integrity_check` ok, no foreign-key violations, old rows in 28 tables kept, 82 card hashes unchanged (owner report).
- Not yet verified in production: `source_records` and `source_uses` exist but are empty, so real archiving and source-use links have not run yet.

Production acceptance of the Yahoo data-quality work on the Air. Yahoo phase 2 and phase 2.1 are both merged to `main` and not deployed.

## Next steps, in order

1. ~~Update the Air and upgrade the database~~ done 2026-12-19: Air on `74cf9fd`, database on schema 19.
2. Repair TRY=X, GC=F and SPY price history: review the dry-run corrections, then accept with `python -m shared.prices.corrections --symbol X --accept`. The command's `--dry` is read-only and refuses an old database.
3. Reanalyse affected companies so the cards use the current financial analysis.
4. Export schema 6 and publish to Decision Desk.
5. Acceptance test on the live site, on mobile and on Telegram.
6. [Daily Radar plan](docs/DAILY_RADAR_PLAN.md) · P1 scan audit policy approved. P1 and P1.1 deployed. Check the first scheduled scan and first actual recovery separately. The P1 implementation prompt is historical.

## State of recent work

| Auditor scope rule and FCF period in Telegram | merged; not deployed | branch `claude/auditor-scope-fcf-period`; `tests/test_auditor.py`, `tests/analysis/test_kpi_messages.py`; 1286 tests pass |

The figure and reading rule cards now tell the auditor to match scope (consolidated or segment), period and unit; evidence of another scope gives `not_found`, a same-scope contradiction still fails. Telegram `card` and `analyze` show the FCF yield with its period from `fcf_window` (TTM or fiscal year). Formulas and export schema unchanged.


| Item | State | Evidence |
|---|---|---|
| Yahoo phase 2 (valuation, `prices_effective`, schema 6 export) | merged in both repos; not on the Air | owner report 2026-12-19 |
| Yahoo phase 2.1 (correction command, share-count date, split guard, unknown currency) | merged; not deployed | branch `claude/yahoo-final-fixes`; `tests/test_yahoo_final_fixes.py` (24); Phase 2.1 report in the audit folder |
| Telegram eight-indicator replies and Buffett questions | merged | [#61](https://github.com/jansoganci/investment-agents/pull/61) |
| Finance leases in total debt, RIVN tenfold debt warning | merged | [#62](https://github.com/jansoganci/investment-agents/pull/62) |
| MU shown as two companies in Decision Desk | merged, fixed | [decision-desk #80](https://github.com/jansoganci/decision-desk/pull/80) |
| NVO ADR ratio (1) | confirmed from the SEC filing | owner report 2026-12-19 |
| Production on the Air, live site acceptance | not independently verified | |

## Known facts

- The Air audit has started. The owner is using the app actively as part of testing.
- The KPI set is still open: the eight-indicator reply and the 23-indicator comparison are not settled yet. The owner will return to it.

- Published export is schema 5 with 81 cards. 20 companies have a fundamental analysis. Only MU has the 23-indicator comparison series.
- Not yet verified on the Air: running revision, stored event dates against saved inputs, the GE replay, the scale scan, the production MCD rerun, refreshed publication and Telegram output.

## Repeat

With a trusted sibling Decision Desk checkout and Node 22+, run `DECISION_DESK_DIR=../decision-desk uv run pytest -q tests/analysis/test_comparison.py tests/export/test_comparison_bridge.py`. Without that variable only the Python side is tested.

Decisions: [DECISIONS.md](DECISIONS.md) · Decision Desk: [its STATUS.md](https://github.com/jansoganci/decision-desk/blob/main/STATUS.md) · Older entries: `docs/archive/STATUS_HISTORY.md`

## Schema 7 producer (B2) and offline contract acceptance (20 December)

Tested in isolation from A2 and production, based on main `d969380` (A1 merged). The schema 7 reader is merged in [decision-desk #81](https://github.com/jansoganci/decision-desk/pull/81), commit `cfa97a4`, with the full repository `kapi` check passing. Live Cloudflare reader version is still unverified.

- Store the actual PEG growth inputs, cap and period, project the stored FCF window and emit fixed missing-value reasons only where known at calculation time. Legacy unknown metadata stays unknown. New exports use schema 7; historical finalized weeks and formulas are unchanged.
- Archived WMT/MU replay without AI: all previous numerical results, scores and warnings exactly match the baseline. WMT PEG 2.6109 uses growth 0.17690508 from 2023-01-31 to 2026-10-31; latest FCF uses FY ending 2026-01-31. MU PEG is unavailable (non-positive EPS base); latest FCF uses TTM ending 2026-12-03. Both Python and the merged JS validator accepted the replay; both rejected malformed or private fields. Isolated Decision Desk validation and build accepted the replay plus legacy documents.
- Initial suite: 1516 passed, 2 source-archive identity tests failed because the snapshot had no Git metadata (235.66 s). After adding an isolated Git checkout, both failed tests and an additional finalized-week regression passed (3/3). Total distinct tests verified: 1519; a single clean full run in the final integrated checkout is still required.
- No production database/card write, AI call, deployment or publication. A2 is separate; recheck the complete suite after integration. Verify the live reader before deploying/publishing schema 7, then run controlled WMT/MU acceptance.
