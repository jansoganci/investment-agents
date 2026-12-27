# Daily Radar and weekly Research

2026-12-27 · Prototype review pending. P1 and P1.1 deployed (sections 6 and 7). P2 architecture approved; P2.1 built locally (section 8). The original P1 prompt is historical. Later phases remain proposed. Keep the existing morning bulletin separate.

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

Decided on 2026-12-27: Workers + D1 ([section 8](#8-p2--private-feed-approved-architecture)).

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

## 6. P1 as built

Merged in [#73](https://github.com/jansoganci/investment-agents/pull/73). Deployed with the database at step 20 (owner's report,
2026-12-27); acceptance of the first scheduled production scan is pending. Names: [glossary](GLOSSARY.md). Command reference:
[schedule](SCHEDULE.md).

**Tested** on disposable data: full suite 1650 passed, 7 skipped (1535 passed, 7 skipped on `main` before). No Eye pass had run since deployment at the last check.

**Recorded (database step 20, new tables only).**

| Table | One row per | Holds |
|---|---|---|
| `eye_scans` | source per pass, registered before the first request | trigger, declared slot and its day, actual start and finish, outcome, fixed reason code, sitemap counts |
| `eye_candidate_sets` | distinct set of new addresses | the sorted `eye_urls` ids, difference-coded and compressed |
| `eye_urls` | new address, once | SHA-256 of the exact address, scheme + host + path, first scan |
| `eye_items` | address processed in a scan | result, reason, HTTP status, article id |
| `eye_processing` | change of state of a summary, company extraction, tag or Inbox line | stage, state, reason, whether it is tried again |

Rows are never deleted. Only a still-open scan is updated. NULL means unknown. The article, the seen address, the item and the article's first
processing states are written in one transaction. No write is open while a model is asked.

**Counts.** Different sitemap addresses = seen before + new (first run: baseline). New = processed items + not processed; the second part has
the scan's reason (page limit, guard, no cookie, block, three failures, other source) or "reason unknown".

**Scheduled coverage (per day).** Three things are reported apart: slots confirmed by a pass that says it was scheduled for that slot of
that day; unlabelled passes (never counted as coverage); and slots whose coverage is unknown because some other pass might have served them
(an unlabelled pass that day or just after midnight, or a scheduled pass whose slot or day cannot be told). A slot is "no pass recorded"
only when no pass could have been it.

**The day's new addresses, each once.** From the exact sets above, per source and in total: occurrences across scans, distinct addresses,
attempts, collected, outstanding (failed, never tried, cut, empty), other final (gone, glossary, skipped) and unexplained. The day is the scan's
(its slot's day when known), so a pass running past midnight stays whole. A source whose sitemap no scan read is "unknown", and the total
says "incomplete". Daily distinct counts are never added up into a week.

**What counts as resolved** (one rule for the day's counts, the open list and the errors view):

| State | Attempts ended in | Meaning |
|---|---|---|
| collected | `read`, at any time | the page was read with its text; the only success |
| closed | else `gone`, `glossary` or `skipped` | no text was collected; not tried again |
| outstanding | else never tried, `failed`, `text_missing` or `empty` | still open; a further attempt ending here resolves nothing |

A day keeps the state its own scans ended with. What happened afterwards is added beside it ("Since then: collected, closed without
collection, still outstanding") and never rewrites it.

**Historical membership, and what it costs.** `eye_scans.candidate_set_id` names the exact set a scan saw; nothing is inferred from first or
last sighting. Scans with the same set share one row, so a guard that stays tripped adds no rows (90 scans of the same 1,000 addresses: one set
of 30 bytes, plus 90 scan rows). A changed set is stored whole, not as a difference from the previous one: a few hundred bytes at most for
realistic sizes (about 2 to 4 bytes per address when ids are scattered, far less when consecutive). The price: membership is decoded in code
(`scanlog.members`), not joined in SQL.

**Growth, measured with assumed volume** (3 passes a day, 2 sources): 13 MB a year at 10 new posts per source per day, 51 MB at 40. The real
volume was not measured. Every retained backup carries the same bytes.

**Processing states.** pending, started (shown as unknown if its run died), succeeded, succeeded_empty, failed (retried or not),
not_attempted (with a reason); no record = unknown. For work saved before the records, only what the article proves is used: a written
summary = succeeded, an empty one = failed, a non-empty company list = succeeded, anything else unknown. "Inbox delivered" means written to
the Drive folder on the Air, not synced or read.

**Behaviour changes.** A repeated sitemap address is fetched once (the guard still counts it as before). An unparseable page is a failed item
and the pass goes on (it still counts toward three in a row). An empty body is reported; the article and `eye_seen` are saved as before.
Messages: the separate cut-page and fetch-failure lines are now one `WARNING` block, also printed before the error when a pass stops early.
Requests, saved rows and model calls are otherwise unchanged (compared before and after on the same fake site).

**Sample** (throwaway database, invented post names, the real commands):

```text
EYE · pass
WARNING — 3 article(s) not readable in this pass:
Emtia Defteri: 1 page(s) were cut by the paywall (text_missing) of 3 read.
Emtia Defteri: 1 page(s) are gone (404/410).
Emtia Defteri: 1 page(s) could not be fetched or read; they are tried again next pass.
Processing failures: 1 (summary 1).
Details: python -m agents.eye.report errors
```

```text
EYE REPORT · today · 2026-12-27 (Istanbul)
Records begin 2026-12-26 20:00; nothing before that is known.

2026-12-27
  Confirmed scheduled passes: 2 of 3 due slots (07:00, 13:00).
  Unlabelled passes: 1 (not counted as scheduled coverage).
  Unknown coverage: 20:00.
  New addresses of the day, each counted once:
    Emtia Defteri: 7 distinct · seen as new 9 time(s) in 3 scan(s) · 7 attempt(s)
      collected 4 · outstanding 2 (never tried 1, cut 1) · other final 1 (gone 1) · unexplained 0
  Pass started 2026-12-27 07:00, finished 07:00 · scheduled for 07:00
    Emtia Defteri: PARTIAL — some pages failed; listed 6 (6 different); seen before 1; new 5; read 2, cut by paywall 1, gone 1, failed 1
  Pass started 2026-12-27 13:00, finished 13:00 · scheduled for 13:00
    Emtia Defteri: PARTIAL — the page limit of one pass was reached; listed 7 (7 different); seen before 4; new 3; read 2; not processed 1 (the page limit of one pass was reached)
  Pass started 2026-12-27 15:00, finished 15:00 · not labelled as scheduled
    Emtia Defteri: PARTIAL — the page limit of one pass was reached; listed 7 (7 different); seen before 6; new 1; not processed 1 (the page limit of one pass was reached)

Switched off in settings now: Dragonomi.

Processing of the 5 article(s) saved in this period:
  Summaries: succeeded 3, failed 1, not attempted 1
  Company extraction: succeeded, nothing found 4, not attempted 1
  Inbox delivery: succeeded 3, not attempted 2
  Tag classification (names touched): succeeded 1
Open now, any age:
  Summaries: 1 failed

Open now (all recorded passes):
  Not collected yet: 1 (0 failed, 1 never tried).
  - https://www.emtiadefteri.com/ornek-yazi-3/ — never tried, new since 2026-12-27 13:00
  Stored without their text (not re-read): 1 cut by the paywall, 0 empty body.
  - https://www.emtiadefteri.com/ornek-kesik-yazi/ — cut, article #2
```

**Known limits.**
- Until the schedule passes `--scheduled --slot`, every pass is unlabelled: no slot is ever confirmed and coverage stays unknown.
- A killed process leaves no finish time; the pass shows as interrupted only once it can no longer be running (3 hours).
- A source switched off has no scan rows; the report names the sources switched off now, not at the time.
- Paths are stored as published. A secret inside a path (not the query) would be kept.
- Existing raw addresses in `eye_seen`, `articles`, the Inbox and `runs.error` are unchanged.
- The page limit leaving posts for the next pass is in the report, not in the warning.
- No external monitor: an offline Air says nothing until someone asks for the report (P5).

### Deployment: pulling is migrating

The first write connection after `git pull` upgrades the database, whether it comes from a job or a Telegram command. Owner procedure:

1. Choose a time with no Eye pass running or due; check that last night's backup exists.
2. `git pull --ff-only`, then at once `uv run python -m shared.db upgrade`.
3. Check: version 20, old row counts unchanged, a new copy in `<data folder>/pre-upgrade/`.
4. Leave Hermes as it is. Passes are recorded as "not labelled". Adding the flags is a later, separately approved step.

A second process that arrives during the upgrade waits up to two minutes, then finds nothing to do.

**Rollback.** (1) If the flags were added, remove them from Hermes **first**: the old program answers `--scheduled` with its usage text and no
pass runs. (2) Revert the code but **keep step 20 in `migrations.py`**: a later step reusing number 20 would be skipped silently on an upgraded
database. Step 20 only adds tables, and the old program works on the upgraded database. (3) Do not restore the pre-upgrade copy unless the
database is damaged: it loses everything collected since.

## 7. P1.1 · recovery, as built

Approved, independently reviewed, merged in [#74](https://github.com/jansoganci/investment-agents/pull/74) and deployed on 2026-12-27. Code: `agents/eye/recovery.py`.

**Tested** on disposable data: full suite 1687 passed, 7 skipped (1650 passed, 7 skipped on `main` before). Upgrade 20 → 21, a recovery and a run of the merged code on the upgraded database (as after a
rollback) were rehearsed on a throwaway database. The independent post-merge suite also passed (1687 passed, 7 skipped).

**Deployment evidence** from the owner-provided Hermes report for `3d611b7` on 2026-12-27. A verified step 20 backup preceded the upgrade to 21. Integrity and foreign keys passed. All 35 existing table counts matched. Both new tables were empty. The today and errors reports ran without changing row counts. Effective limits were three retries per item per stage, 20 hours apart, up to ten items per stage per pass.

**Live checks still pending**

- [ ] Match the first scheduled Eye run to scheduler evidence and reconcile source, item and processing outcomes. Keep undeclared slots unknown.
- [ ] Verify the first naturally eligible recovery against its original failure, attempt history and final disposition. A quiet scan with no eligible work leaves this check pending. Do not force a failure or backfill historical entries.

**What is taken up.** Only what step 20 recorded.

| Left open | Recovery |
|---|---|
| Cut article | asked again only after the same site has given a full page since it was found cut (and since its last try) |
| Empty article | asked again; once it has met the paywall, it follows the cut article's rule |
| Summary failed or interrupted, also one given up as `''` | asked again |
| Company extraction failed or interrupted, also `[]` stored after every model was cut | asked again; a failure no longer stores `[]` |
| Tag or company name that failed or was left out | asked again on its own |
| Inbox line not written, or interrupted | written once; an address already in an Inbox file is only recorded as delivered |

**The paywall rule, per site.** The latest paywall answer counts, whether it came from a new post or from an article read again. Until the
same site gives a full page newer than that answer, none of its cut or empty articles is asked and none uses up a try. The other site is
not affected.

A recovered article keeps its title, date and tags; only the text is filled in, and what was there first goes to `eye_originals`. It then
gets its summary, companies and Inbox line like a new post, and Research can read it like any post.

**Never taken up:** anything without a step-20 record (cut articles, `''` summaries and `[]` lists from before P1); "nothing found"
answers; pages that turn out gone or glossary; a backfill of any kind. **Not changed:** a page whose fetch failed is still tried again
every pass, without a count, as before.

**Limits** (`settings.yaml`, `eye.recovery`).

- 3 retries per item and stage after the first try, at least 20 hours apart, at most 10 items per stage in one pass.
- New posts and first tries go first. Cut and empty pages use only what is left of the pass's page limit, with the same pauses; a cut or
  failing answer ends that site's turn for the pass; a block stops the pass.
- A retry is counted before it is made, so a killed process still used it. A refusal by the monthly AI limit asks nobody and is not counted.
- When the retries are used up, an `exhausted` row is written, the pass warns once, and the report lists the item under "Given up on".
- `max_attempts: 0` switches all retrying off, including retries the program made without limit before. It is not the old behaviour.

**Records (database step 21, new tables only).** `eye_recovery`: one row per step of a retry. `eye_originals`: the article as it was. No
step-20 row is changed. A day's counts use only that day's scans, so they stay as they were; a later recovery appears as "Since then:
collected". The report shows retries of the period, items given up on, and where each cut or empty article stands.

**Cost.** At most 3 more tries for an item that failed, each at most two asks per model in the chain, inside the existing monthly limit.

**Known limits.**

- A cut article waits until the same site publishes something that comes in full. No new post, no retry.
- On a site where some posts are cut even with a valid login, each such answer pauses that site's recovery until the next full page.
- A post cut even with a valid login (a higher tier) uses its three tries and is given up.
- Given-up companies and names can still be asked by hand (`python -m agents.eye.companies --fill`, `--classify`). Given-up summaries, cut
  articles and Inbox lines have no command to try again.
- If an Inbox file that received a line is moved away before the delivery is recorded, the line can be written twice.
- Retries of two passes running at once cannot overlap; first-time work still can, as before.

**Deployment.** Pulling is migrating, as in section 6: choose a time with no pass running or due, check the backup, pull, run
`uv run python -m shared.db upgrade`, check version 21. No Hermes or schedule change. The first pass afterwards starts on what failed since
P1 went live, so old posts can appear in that day's Inbox. **Rollback:** revert the code but keep steps 20 and 21 in `migrations.py`; the
previous program works on the upgraded database. Do not restore the pre-upgrade copy unless the database is damaged.

## 8. P2 · private feed, approved architecture

Approved by the owner on 2026-12-27. Replaces the comparison asked for in section 5C. Data shape: [RADAR_CONTRACT.md](RADAR_CONTRACT.md).

### Permanent constraint: Cloudflare costs $0 a month

No paid plan and no paid feature, ever. If P2 cannot run inside the free limits, it is reduced or stopped, not paid for.
AI spend is separate and stays inside `budget.ai_monthly_max_usd`.

### Architecture

```text
Air: SQLite (source of truth, keeps everything)
  -> Turkish sentence, made once
  -> radar.v1 view (last 90 days, allowlisted) -> only what changed, in batches
  -> HTTPS, Access service token -> small ingest Worker (write only) -> D1 (a disposable copy)
Reader: karar.truecost.lol behind Access -> Pages Functions /api/radar/* (read only) -> D1
```

The D1 copy can always be rebuilt from the Air. No article data goes into Git. News needs no frontend deploy. The weekly
export and publishing do not change.

### Phases and acceptance

Phase boundaries as approved on 2026-12-27 after the P2.2 analysis. They replace the earlier table, which put the read API and
the page in P2.2.

| Phase | Content | Accepted when |
|---|---|---|
| P2.1 | local only: contract, view, change detection, 90-day window, stored Turkish sentences, AI limits, tests with a stand-in model | full suite passes; no body or portfolio field can be read or written; a sentence is asked once; an unchanged record is never resent; independent review done |
| P2.2 | **synchronization only**: sync command, ingest Worker, D1 schema, a development database first, then activation | anonymous requests are refused on every route; duplicate, out-of-order and interrupted deliveries end right; writes are measured against the limits; rollback written; sync scheduled in Hermes and watched for a week |
| P2.3 | read API in Pages Functions and the page in Decision Desk ([design](RADAR_READ_API.md)) | read limits designed and measured; live check on phone and desktop; a stopped sync shows as stale, not as empty; the existing "Piyasa Radarı" page is not broken |

**Still to build on the daily screens** (shown as "—" until then; each needs its own design and approval;
[data and cost](RADAR_READ_API.md#missing-backend-capabilities)): event clustering with repeats and conflicts · directional
analysis per topic and horizon, with evidence · macro · themes · daily sector and company views (the entities exist; only
companies appear on post cards and in search) · Turkish summaries (built, off) · scan slot and retry times.

P2.2 is built in five packages, A to E ([RADAR_SYNC.md](RADAR_SYNC.md#packages)): local code and tests · resources ·
credentials · controlled first sync · activation. Each phase and each package starts only when the owner says so.

### P2.2 · Cloudflare usage safeguards

Known on 2026-12-27 from a read-only inspection:

- The account's Workers plan is **UNKNOWN** (the billing API refused; usage hints at a paid plan but does not prove it). The
  design assumes the free limits. No resource is made before the owner confirms the plan. On a paid plan, going over a limit
  is billed instead of refused, so the caps are the only protection. **Since then:** the owner read Workers Free in the
  dashboard the same day, and the resources were made; dev was then switched off ([what exists](RADAR_SYNC.md#what-exists)).
- Free limits: D1 5,000,000 rows read and 100,000 written a day for the **whole account**, 500 MB a database, 5 GB in all;
  Workers and Pages Functions 100,000 requests a day, 10 ms CPU a request; Pages 500 builds a month.
- Other projects in the account already use about 45% of the daily D1 read quota on average and 63% at the peak seen.
  Radar running out of quota can stop them too.

Requirements:

1. Only D1, one Worker per environment, Pages Functions and Access. No R2, KV, Queues, Durable Objects, cron, Workers AI or
   Vectorize.
2. Writes: the Air stops at 20,000 expected rows a day and the Worker at 25,000 counted rows; 25 records a request; the first
   fill is spread over days. A quota error stops the sync until the next day, with a message; no retry loop.
3. Reads (P2.3): Radar aims to stay under 500,000 rows a day (10%). Stored day counts, indexed queries, at most 50 items a
   page, search limited to 30 days by default, cached answers.
4. Storage: above 350 MB the Worker takes removals only; the cloud window is then shortened. The Air keeps everything.
5. Access: every route checks the Access token and refuses when it cannot; previews use the development database.
6. Ingest: service token, a size limit, the radar.v1 check again, no replacement by an older batch.
7. A switch that stops the sync (and in P2.3 the read API).
8. News never triggers a Pages build; preview pushes are kept few.
9. Cloudflare budget alerts only send mail. They are a warning, not a limit.

### P2.1 as built

Merged in PR #76; not deployed on the Air. Code: `shared/radar/`. Database step 22 adds four tables and changes nothing existing: `radar_translations`,
`radar_translation_log`, `radar_ai_spend`, `radar_deliveries`. The Eye, its recovery, the bulletin, the weekly export and the schedule are not
changed, and nothing calls Radar by itself.

| Command | Does |
|---|---|
| `python -m shared.radar status` | reads only: window, Turkish states, batches waiting, Radar's AI spend |
| `python -m shared.radar build --out DIR` | writes the batches to a folder outside the repository; sends and records nothing |
| `python -m shared.radar translate` | the Turkish sentences; does nothing while `radar.translation.enabled` is `false` |

**Translation.** The Eye's English sentence only, through the `cheap` model chain. Stored under the hash of the sentence, so it
is asked once; a later model or prompt change does not ask it again. An answer with different numbers, advice, or no usable
text is not stored. At most 3 tries, 20 hours apart, a retry on its own.

**AI limits** (`settings.yaml`, `radar.translation`): off by default · Radar's own ceiling $10 a month · 600 sentences a day,
200 a run · the program-wide monthly limit on top, unchanged.

- **One run at a time.** A file lock (`radar-translate.lock`, beside the database) is held for the whole run and released by
  the system when the process ends. A second run asks nothing and says why. So two runs cannot pass the daily limit or the
  ceiling together.
- **Each call has its own time.** A run can cross midnight or a month's end, so the clock is read again before every call:
  the money goes to the UTC month and the sentences to the Istanbul day in which it was set aside, and both limits are checked
  against those.
- **Money is set aside first.** Before each call its worst case is written to `radar_ai_spend`; the call is made only if it
  fits under the ceiling. Afterwards the figure is corrected to the recorded cost.
- **Worst case:** one request (no fallback model, no automatic resend) × the prices in `settings.yaml`; input tokens counted as
  bytes of text plus 1,000, output as `max_tokens`. It holds as long as the listed prices do.
- **No bound, no call:** a model without a listed price, or one through OpenRouter. So translation has no fallback: when the
  first `cheap` model is down, it waits.
- **Unknown cost stays counted.** A call with no token count (timeout, provider error, missing key, killed run) keeps its worst
  case until the month ends.
- **A killed run** leaves no lock and no stuck sentence: the next run closes its `started` rows as `interrupted` and gives the
  try back. Its place in that day's limit is not given back, because the model may have been asked.

**Cost, estimate, not measured:** about $1 a month at today's volume (606 posts a week), about $9 at ten times; the first fill
of 90 days about $2–3 once, over about two weeks at 600 a day.

**Known limits.**
- A run killed between the model's answer and the save pays for that call again; the ceiling counts both.
- The lock is for one machine and a local disk, which is where the database already has to be.
- A long outage can use up part of the month's ceiling with calls that were probably never billed (about $0.02 each).
- `build` and `status` read all articles each time; fine at today's size.
- The view does not know whether a post's body was empty, because it may not read bodies: such a post shows `summary_status:
  none`.

**Deployment (not done).** Pulling is migrating, as in section 6: no pass running or due, backup checked, pull,
`uv run python -m shared.db upgrade`, version 22. **Rollback:** revert the code but keep step 22 in `migrations.py`.
