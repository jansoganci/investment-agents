# Daily Radar and weekly Research

2026-12-27 · Prototype review pending. Proposed implementation and acceptance checks; only P1 (section 6) has code, not yet merged. Keep the existing morning bulletin separate.

## 1. Review the view before changing collection

- [ ] Use a frozen news sample. From a topic count, reach every underlying post and its event. Show conflicting claims and missing evidence. Show the selected date, source, scope and data freshness on mobile and desktop.
- [ ] Check a repeated event, a multi-topic post, a forecast and a missing scan. Keep simulated failures isolated from observed data. No portfolio data, account details or raw articles in Git or public output.

## 2. Eye and operational visibility

- [ ] Audit the three scheduled scans per Istanbul day for each enabled source. Start with Emtia Defteri. Enable Dragonomi only after access and extraction tests. Disabled sources have no expected runs.
- [ ] Persist expected slot, attempt, start/end, source, last success, retries, coverage, error and publication acknowledgement. Distinguish zero new posts, partial, failed, missing and unknown. A separate heartbeat monitor must detect an offline Air. Test expired login, partial pagination, parser failure, missed slot, stale publication and recovery.
- [ ] Reconcile discovered items = existing + new + unresolved fetches, then new = complete + pending + failed. Keep rejected IDs and reason. Check source coverage separately. Retries must not inflate counts.
- [ ] Propose immediate alerts and one daily Hermes digest after the last scan (21:00 candidate), even on quiet days. Include gaps and a private Decision Desk link. Verify delivery separately. No scheduling or sending at this stage.

## 3. Daily Radar (2A)

- [ ] Keep source ID, canonical URL, post ID, publication, event, first seen and processed timestamps, versions, tags and companies including exchange/ticker when resolved. Unknown dates stay unknown. Keep original evidence private. Link posts to events and persistent topics many-to-many.
- [ ] Count distinct posts and events in code. Show day, week, month, quarter and custom ranges, comparable prior periods and incomplete coverage. A repeated story adds no confirmation. Count a post once per topic. Distinguish macro, commodity, sector, theme and company.
- [ ] Separate reported facts, claims, forecasts and interpretation. For each direction name the affected price or margin, horizon and evidence. Keep mixed or unknown cases. Compare forecasts only for compatible instruments, units and periods.
- [ ] Validate references, values, units and dates in code. A fresh model call checks the summary against source text. Missing evidence, failed checks and unavailable models cannot pass. Preserve versions, review reasons and timestamps. Source truth requires separate corroboration.
- [ ] Backfill the full historical corpus in resumable batches after cost review. Re-run twice without duplicates. Process deltas thereafter. Respect the existing monthly budget and test with isolated data.

## 4. Weekly Research (2B), later

- [ ] Group events, shortlist changes, research economic exposure, challenge independently, then track outcomes. Pilot up to five new cases per week. Revisit changed theses separately. Test novelty, materiality, duration, expectations and falsifiability without fixed weights or invented defaults.
- [ ] Support both event-to-company and company-to-market paths. Identify winners and losers, alternatives, inventory, pricing, scenarios and break conditions. Check issuer evidence and ETF holdings, roll costs and liquidity. Hand only eligible issuers to Analysis via stored records. Flag unsupported instruments explicitly.
- [ ] Replay with only information available at the cutoff. Track economics, margins and benchmark-relative results separately. No trading. Require a separate audit and owner approval before rollout.

## 5. Backend review and handoff · 2026-12-27

Design proposal only. No approval to implement, change jobs, spend, migrate, export or deploy. Evidence used: investment-agents afa661e, decision-desk 52dc08b, Piyasa-Radari-Gunluk.html (private local prototype). Production database, active schedules, access policy and billing were not inspected.

### What the screens require

| View | Reuse | Missing contract and acceptance |
| --- | --- | --- |
| Daily Radar | Eye articles, confirmed tags and companies in agents/counter/count.py | Group by Istanbul publication date and source. Return distinct article and event counts per entity plus direction counts per target and horizon. Clicking a number must reproduce its unique IDs under identical filters. |
| Feed | agents/eye/store.py stores URL, site, title, publication, creation and text availability | Stable IDs, Turkish summary, source link, status, evidence trail, event siblings, entities and optional exchange/ticker. Search by ID, text and entity with Turkish casing. Unknown publication dates have their own bucket. |
| Trends and company discovery | shared/export/allowlist.py weekly posts_7d and decision-desk site/agents/radar.js | Keep existing weekly contract and Research history. Distinguish confirmed weekly counts from provisional daily classifications. Show coverage gaps, partial weeks and new entities without dividing by zero. |
| System health | shared/runlog.py job state and agents/eye/run.py in-memory Tally | Persist each source and slot, skipped or aborted work, processing backlog and last acknowledged snapshot. Distinguish missing telemetry from zero articles. |

Prototype pitfalls: IDs and dates inferred from row order, single-topic lines and a hand-built repeat map cannot be production identifiers. The last row for an event currently wins. Filtering before grouping can change the verdict. Resolve evidence first, then filter. A repeat can appear on multiple dates. Show both referenced events and genuinely new events. Never add daily unique counts to derive a multi-day unique count.

### A. First candidate batch for Claude · observation only

1. Inspect current main, AGENTS.md, schema migrations, agents/eye/{__main__,run,store}.py, shared/runlog.py and docs/SCHEDULE.md. Report drift before editing. Confirm how a scheduled slot is distinguished from a manual invocation. Documented slots are 07:00, 13:00 and 20:00 Istanbul. Never infer an actual scheduled success from time proximity alone.
2. Propose scan_attempt (run ID, source, nullable slot, attempt, trigger, UTC timestamps, outcome, reason, coverage, counters) and scan_item (attempt, local URL key, nullable article ID, disposition). Register enabled sources before discovery. Capture progress alongside committed items. Preserve completed work on PassStopped, mark untouched sources, distinguish stale running from a completed attempt. Never record cookies, full response bodies or secret-bearing URLs in logs.
3. For a complete normal sitemap, unique unseen candidates = read + text_missing + glossary + gone + failed + waiting + skipped. Use disjoint final item states per attempt. Baseline is separate. Unavailable sitemap means unknown denominator. Guard refusal leaves unprocessed items waiting with reason. Reconcile by URL across retries, separate first discovery from retry workload. An incomplete paywall record in eye_seen may not be retried automatically. Do not change retry policy. Seen URLs do not prove full coverage or detect revised pages.
4. Track summary/classification independently from acquisition. after_reading can process older articles. Attribute processing results to article IDs and processing runs. Never subtract all summaries generated today from today's new reads.
5. Acceptance on isolated fixtures: baseline, quiet success, disabled site, missing cookie, partial text, glossary, removed page, cap, guard, explicit skip, duplicate URL, network failure then recovery, blocked first source, crash, late post and older AI backlog. Reconcile per attempt and distinct daily totals. Verify upgrade and repeat migration on disposable DB. Run focused and full tests. Provide redacted before/after sample, rollback plan and one PR. Stop for review. No changes to scraping cadence, prompts, alerts, Counter, Research, export or UI.

### B. Processing model and audit

- Reuse articles and eye_seen. Add versioned article summaries and entity links (macro, commodity, sector, theme, company). Map aliases to canonical IDs. A bulletin can contain multiple events. An event can reference multiple articles. Store event time, first observation, underlying source, revisions, confidence and merge reason. Keep source statements separate from interpretations.
- Store impact by event, entity, metric, horizon and revision with direction, evidence IDs and explanation. Examples: copper price, issuer operating margin, sector demand, storage installations, inflation rate. Allow multiple targets. Separate price observations from drivers and attributed forecasts. A price-only article contributes no causal vote. Conflicting supported drivers can be mixed. Missing evidence is unknown, never neutral. No generic positive/negative macro score.
- Preserve original English summaries. Derive Turkish text from available evidence and cache by input hash and model/prompt version. Check all references, units, numbers, periods and conversions. Review highlights independently. Mark unreviewed content explicitly. Exclude failed claims from highlights. Record review version, cost and time. Do not equate faithful summaries with independent corroboration.
- Fixture expectations: 4605–4662 = 58, 4663–4708 = 46, combined = 104 posts. The prototype groups 4615/4617/4619/4704 into one sale. Keep 4640 and 4662 separately traceable. Check 4644 as a multi-topic bulletin. Validate against original IDs before expanding to the full week. No private fixtures in Git.

### C. Private delivery and cost experiment

- Keep local SQLite authoritative. Propose separate radar.v1 allowlist and read model, independent of weekly schema 7. Deliver manifest (schema, snapshot ID, as-of, coverage, source status, counts, checksum), topic summaries, paginated feed, event detail and sanitized health. Snapshot ID and filters must match across drill-downs. Reject incompatible versions. Never export raw text, holdings, internal logs or credentials.
- First compare a private versioned JSON snapshot with Worker + D1 using the same 104-record sample and projected 5,000+ volume. A static snapshot with local filtering may suffice. Choose D1 if query volume, growing history or incremental updates justify it. No Git push per scan required in either proposed path. Check actual plan, build minutes, read/write volume, storage, request costs and access boundaries before choosing. Three pushes alone cannot establish a bill.
- Proposed path: Hermes schedules an Air publisher, which sends an authenticated, idempotent batch to a restricted Worker. Separate read and write permissions. Enforce authentication on every data route and origin. Verify anonymous rejection, redaction, duplicate delivery, out-of-order updates and interrupted writes. Activate only validated complete snapshots, retain last good data with stale warning, publish health independently. A remote monitor checks missed heartbeats against expected slots and grace time. Test independent notification delivery with Air offline.
- Proposed sequence: A telemetry, B minimal feed and private delivery trial, C enrichment and audits, D digest and external monitoring, E historical replay and weekly Research. Dependency: Gate external publication on owner approval and privacy tests. No automatic production cutover.

### Owner preferences awaiting confirmation

Private single-reader site with title, link, short summary and tags only plus approved derived metadata. Direction across all five domains with explicit metric. Separate price-only observations. Aim for refresh after each of three scans. Code checks for every record, second model for highlights. Proposed Radar ceiling USD 10/month within existing total budget, measure before approval and preserve collection if exhausted. Dragonomi target 2027-01-05 subject to access tests, no automatic enablement. Keep Sunday Research running until replacement is live and accepted. No change to these settings in this PR.

## P1 handoff

Owner decisions recorded 2026-12-27. These six choices govern P1 and its downstream consumers. Other preferences above remain proposals.

| Choice | P1 evidence | Operational rule |
|---|---|---|
| 1B | Per-pass issue summary plus Istanbul daily totals | Routine success stays quiet. Evening digest later. |
| 2A | Preserve transient failure and subsequent attempt separately | Retry only during the next scheduled pass. No extra timer, bypass or automatic login retry. |
| 3A | One aggregate warning payload for the whole pass, including source, counts and reasons | One unreadable article is enough. Include partial text. Preserve existing safety warnings. No per-item spam. |
| 4A | Retain sanitized attempts and item history indefinitely | No expiry or duplicate article bodies. |
| 5 | Read-only daily, seven-day and unresolved issue queries | Later Hermes commands: /tarama, /tarama 7, /tarama_hata. No /tara. |
| 6A | Track text_missing as unresolved and recoverable even when already seen | Only after session recovery. No active refetch in P1. Preserve original evidence and link later resolution. |

### Claude implementation prompt

Implement only P1 scan observability in jansoganci/investment-agents after owner dispatch. Read AGENTS.md, the approved decisions and section 5A of this plan at the supplied documentation commit. If the planning PR is open, read it separately and base the implementation branch on current main in an isolated worktree. Do not modify or merge the documentation branch. Report the proposed schema, file list, risks and test strategy before coding, respecting repository approval rules. No stock-specific behavior changes.

1. Persist per-source attempts and item outcomes using existing run IDs and migration conventions. Keep timestamps UTC and report days in Europe/Istanbul. Preserve source identity, retry lineage and first discovery. Do not infer scheduled slots from time alone. Mark unknown trigger, missing evidence or incomplete discovery explicitly. No invented historical scans.
2. Follow the reconciliation and failure paths in section 5A. Commit progress atomically with item writes. Preserve completed work on abort. Account for the current popped item and unattempted queue. Never turn an unknown total into zero. Derive daily distinct candidates separately from attempts. Keep acquisition, summaries and tagging separate. Treat unavailable processing evidence as unknown.
3. Provide local read-only queries for today, seven Istanbul calendar days including today, and unresolved items. Produce a sanitized, testable aggregate warning result for one or more unreadable items across sources. Preserve historical failures after resolution. Use the existing transient retry path. Do not change scheduling, login behavior, outbound notification delivery or fetch volume.
4. Include isolated migration, rollback and repeat-run tests plus all section 5A fixtures. Demonstrate one failed URL recovered next pass (two attempts, one distinct URL, zero open failures), one text_missing still visible after a later quiet pass, and one unreadable item triggering exactly one aggregate warning. Test two sources failing together, interrupted work, cross-midnight activity and absence of secrets. Confirm no additional model calls.
5. Run focused tests and the full suite on disposable data. Provide a redacted reconciliation example, actual test results, migration and rollback notes, known limits, branch and head SHA. Open one implementation PR after checks pass and stop for independent review. Do not merge, deploy, operate the Air, touch live data or credentials, change model settings, add Telegram commands, build UI, publish data, run historical backfill or alter Sunday Research.

## 7. P1.1 · recovery (documented, not implemented; needs owner approval)

P1 makes these visible and changes none of them. Recovery adds records; it never rewrites history.

| Left open | Today | Proposed rule | Watch |
|---|---|---|---|
| Cut or empty article | marked seen, never re-read | re-read only after a session check gives full text; keep the first partial text | guard, page cap, pauses; `INSERT OR IGNORE` on `articles` must change |
| Failed summary | `sentence = ''`, never asked again | a bounded number of retries | cost limit per month |
| Failed company extraction | all models cut stores `[]` | stop storing `[]` on failure; bounded retries | re-checking old `[]` rows costs money: ask first |
| Failed Inbox delivery | never offered again | deliver once more per article | no duplicate lines |
| Failed tags | asked again every pass without limit | bounded retries, then needs you | names the model keeps leaving out |
