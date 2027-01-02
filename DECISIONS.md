# Decisions

Newest first. Each entry has a status: `active`, or `superseded` with a link to its replacement. Implementation details live in code, tests and `docs/`. Record here only the decision, the reason and the scope.

## 2027-01-02 | Agent 5: the code for the real reranker models, without installing them

Status: active (approved by me). Reason: 7a passed its final audit; the code can be written and checked before gigabytes are downloaded. [Design](docs/AGENT5_RERANKER_RUNTIME.md).

- **Step 7b is split. Only 7b-1 is approved:** code, tests and documents. Installing packages, downloading a model, running one and any work on the Air need my word later.
- **PyTorch and Transformers in an environment of their own.** The project's dependencies do not change. The two models, their revisions and precisions stay as in the entry below.
- **A real model runs only when it is asked for by name.** No fallback to another device, precision, model or to made-up scores.

## 2027-01-02 | Agent 5: the local reranker comes next, in four steps

Status: active (approved by me). Reason: on the Air none of the four orders of package 2 passed, so the condition of package 7 is met. [Design](docs/AGENT5_RERANKER.md).

- **Package 7 comes before packages 3 and 4.** This changes the order of work in the entry below; its rules and targets stand.
- **Four steps, each on my word:** 7a the tool, tested on made-up data; 7b an environment of its own, the download and a test of the machine; 7c the real 265 candidates; 7d audit and decision. **Only 7a is approved.**
- **Two models, each alone:** `modernbert-tr-reranker` (fp32) and `bge-reranker-v2-m3` (fp16), on the Air's graphics chip. No third one, no mixing of scores.
- **What a model reads:** my original question, and of each post the title and one window of at most 900 characters around the passage of its best search.
- **The targets are not loosened:** 44 of 48, no post of a single search lost, 60 seconds with loading, 2 GB, no growth of swap. Quality and machine must both pass.
- **My seven open answers stay open** for now, so that the results can be compared with packages 1 and 2.

## 2027-01-02 | Agent 5: the roadmap is accepted, the offline replay comes first

Status: active (approved by me). Reason: the first real answer lost 13 of 48 known posts before sorting; I want to know why before anything is changed. [Roadmap](docs/agent-5-roadmap.md).

- **The present design stays.** The nine packages and the targets are accepted; each package starts only on my word, one change at a time.
- **No embeddings, vector database or new ranking rule now.** Each has a condition in the roadmap.
- **Package 1, the offline replay, comes first:** no model call, nothing in Agent 5 or Radar changes.
- **Trials run on the Air, on the existing copy of the database.** Each run there needs my word.
- **Hermes labels, I check the sample.** New work starts from the Agent 5 branch, which is not merged into `main` yet.

## 2026-12-30 | Agent 5's first version: my question, answered from the news

Status: active (approved by me: write it, test it on made-up posts, then on my stored posts). Reason: I want an answer with sources, not a list of posts.
[Design](docs/INTERPRETATION_AGENT.md), [literature](docs/AGENT5_LITERATURE.md).

- **It answers only when I ask.** It never asks itself questions, now or later.
- **Three parts:** what the news says, each claim with its source; its own interpretation, separate and labelled, with its basis and what would prove it wrong; what
  the news does not say.
- **The model decides nothing.** When posts disagree both are shown, and nobody says which is right.
- **A claim its post does not fully support is removed**, and the answer says how many were.
- **The interpretation speaks of sectors and groups**, no single company for now.
- **ChatGPT subscription for now;** one question at most a tenth of the five-hour allowance, kept by limits on posts because code cannot see the allowance.
- **Any problem comes to me first.** The trial on real posts, merging and the Air each need my word. This changes "Agent 5 comes later" in the entry below; the rest of it stands.

## 2026-12-30 | Radar's search is accepted as it is and frozen

Status: active (approved by me). Reason: the practice run brought mostly useful posts and an estimated 87% of the related ones; above 80% is enough
for me now. [Results](docs/RADAR_SEARCH_TRIAL.md#practice-results-2026-12-30).

- **This is my acceptance, not a passed test.** The target of 90% found was missed in the practice run (86.8%, an estimate), and the eight measuring
  questions were not run.
- **Frozen:** no further work on the search, its orders or its word forms until a real need shows up.
- **The eight measuring questions are kept** unchanged for a later test of Agent 5's own searches.
- **Agent 5 comes later**, on my word. It is still not designed or approved.

## 2026-12-30 | Radar files and finds posts; it no longer takes them apart

Status: active (approved by me; documents only). Reason: the purpose is to find and use the news later. Taking every post apart in advance
is much harder than that, and two trials missed their targets. [Design](docs/RADAR_SEARCH.md).

- **Radar's task:** return the related posts for a subject, a name and a period, completely and with little noise. The original text is what counts.
- **Details are read when a question is asked**, by Agent 5, from the original posts. Agent 5 is still not designed or approved.
- **First step:** SQLite's full-text search with the tags and companies Eye already stores. No AI call per post, no new dependency.
- **Subject labels, institutions, grouping or search by meaning** come only if a measurement shows what is missed, one at a time.
- **Targets:** at least 90% of the related posts found, at least half of the returned posts related, and at least 80% of the first 10 results
  related in each question with 10 or more related posts.
- **Turkish stems that change:** their effect is measured; no extra library or complex solution for now.
- **Eye's sentence and tags in the BM25 order** are an alternative to be measured, not a requirement.
- The design and its twelve test questions are approved.
- **Suspended, not deleted:** the 20-field record, `extract.v4` and `radar.v2` delivery. The 30-post trial is not run.
- **The search keeps no table:** its index is built in memory and used again within one process. Its answer is also given as JSON, for Agent 5 later.
- **The trial:** the searches are fixed before any result. Hermes marks the posts; I check one random mark for each question and every disputed one. 20
  random posts and at most 150 posts to read for each question. The four practice questions run first, the eight measuring ones separately. The
  share found is reported as an estimate, never as the real coverage of the archive. If a random post turns out to be related and unread posts are
  left, that target is INCONCLUSIVE, for the question and for the average.
- Building the search and its trial tool is approved (2026-12-30); updating the Air and running the trial each need my word.

## 2026-12-29 | Eye collects, Radar structures, a later Agent 5 interprets

Status: active, except what Radar does with a post: superseded by "Radar files and finds posts" (2026-12-30) (approved by me; documents only, no code changed yet). Reason: a news record must be complete and checkable;
conclusions mixed into it are neither. The existing architecture and names stay:

| Part | Responsibility |
|---|---|
| Agent 1, Eye | collects every post, keeps its original text and later versions, one neutral sentence, companies, tags |
| **Radar** (a layer, no agent number) | between Eye and Research: turns what a post states into structured records |
| Agent 2, Research · Agent 3, Analysis · Agent 4, Portfolio | unchanged |
| Agent 5, Interpretation | economic meaning; planned, built only on my word |

- **Radar records** companies, commodities and their products, places, sectors, dates, amounts, units and currencies, status, the
  changes and causes the post states, source and evidence, and links posts about one event. **Radar and Eye do not** predict
  prices, turn a supply change into a price direction, name winners and losers, look for opportunities, write a thesis or
  connect events economically: that is Agent 5.
- **Evidence** may be several sentences or paragraphs of the same post, as long as together they state the information
  explicitly. A model's own conclusion is never recorded. Uncertain information is stored as uncertain, never guessed.
- **Plan and proposal** are separate statuses: decided is not the same as suggested.
- **Views, ratings and target prices** are stored as structured records with their source and with whoever holds the view.
  They never count as something that happened, and they are never the system's own advice.
- **Duplicates:** the same address with the same text is stored once (target 100%). Similar posts are never deleted; they are
  linked to one event. When the content behind an address changes, every version is kept. This supersedes "a post that is
  edited later is not read again" (roadmap, Agent 1 rule 11) once it is built; how changes are found is still a proposal.
- **One AI call for Eye and Radar** may be evaluated as a technical saving. Their responsibilities stay separate: each
  checks and stores its own part, and Eye works without Radar.
- **Targets, measured separately** (for the v5 prototype replaced by the entry "Radar v5: one improvement round")**:** collection, usable answers, company and commodity, number and unit, status, important
  information found: 99% each. Original text kept: 100%. Whether 99% can be reached where meaning is judged is not known.
- **First trial candidate for Radar:** DeepSeek Flash, thinking disabled, strict mode, one post per call; compared with five
  posts per call. Another model only if a measurement asks for it. This switches nothing on; each paid trial needs my word.
- **Existing work is kept.** What does not fit Radar is listed for Agent 5 in the
  [notebook](docs/INTERPRETATION_AGENT_NOTES.md), which keeps measurements and unproven hypotheses apart.

Research reads the posts themselves today, not Radar's records; changing that is a decision of its own. No folder is renamed.
Partly supersedes the 2026-12-27 "enrichment engine" entry: the impact rules approved there move to Agent 5. The rule on
separate price columns (2026-12-28) stays in force there.

## 2026-12-28 | Production `DAILY_WRITE_LIMIT` raised to 50,000 rows

Status: active; applied on Cloudflare by my approval. Reason: the day's 25,000 was almost used (24,942) with the transfer
unfinished. Scope: the `radar-ingest` production Worker variable only; the code default stays 25,000,
`ENRICH_DAILY_WRITE_LIMIT` and the Air's own limits are unchanged, the plan stays Free (100,000 written a day for the
whole account).

## 2026-12-29 | Radar v5: one improvement round, judged against the post

Status: superseded by "Radar files and finds posts" (2026-12-30) (approved by me; prototype only, no paid call, nothing live). Reason: the first trial missed its targets, but two sets of
labels for the same posts also differed, so the score mixed errors with choices. Definitions: [Radar v5](docs/RADAR_V5.md#the-audit-judged-against-the-post).

- **The 20 fields stay.** Inside `numbers`: a qualifier (exact, about, greater_than, less_than, at_least, at_most) and the meaning
  `probability`. One measure is added, `shipment_volume`. No rules for single posts and no growing word lists.
- **Unsupported records are held, not deleted**, and reported. Quality is shown before and after the gate; a target counts as reached
  only when both reach it, and the coverage of the accepted records is measured too.
- **Wrong information is worse than missing information**, but important developments must be covered.
- **Targets:** usable answers 99%, precision 90%, coverage 85%, number and unit 98% (counted one by one, not by record), company, commodity
  and status 95%, unsupported at most 2%; at most $10 a month and 20 minutes for 100 posts. For this prototype they replace the 99%
  targets of the entry "Eye collects, Radar structures" below.
- **One post a call**, DeepSeek Flash, thinking off. 30 new posts decide. If they miss the targets, the question is not corrected again: a
  stronger model once on the same posts, then stop. Each paid round needs my word.
- The older automatic score is kept for comparison.

## 2026-12-29 | Radar's simplified record: 20 fields, and how it is measured

Status: suspended by "Radar files and finds posts" (2026-12-30) (approved by me; schema and measuring only, as a prototype: no model call, nothing live). Reason: 28 v4 fields mixed
facts with conclusions, and counting filled fields would push a model to invent. Design: [Radar v5](docs/RADAR_V5.md).

- **20 fields.** `category` is the general subject, `metric` exactly what is measured, from a controlled list. A measure the list
  does not know is `other`, never the nearest name.
- **Statuses:** happened, planned, proposed, forecast, claimed, opinion, unclear. Forecasts, views and target prices are stored
  with their source; judging them is Agent 5's work.
- **An empty field is correct when the post does not say it.** Missed, invented, wrong and unclear are different outcomes. Success is
  measured against facts labelled beforehand, not against 20 fields; rightly empty fields are in no rate. Technical validity is separate.
- **Eye keeps its present tasks and gets no new one**, so the combined Eye and Radar call is not pursued.
- **Repeats:** the same post is stored once, changed versions are kept, other sources of one event are linked and never deleted.
- Real trials (DeepSeek Flash, thinking off, strict mode, one post against five) come later, together with me.

2026-12-28 · Radar E (active). Enable radar.v1 sync on invocation after the verified first fill to keep Decision Desk current. Scheduling is separate. Keep enrichment, translation and radar.v2 delivery disabled.

## 2026-12-29 | Tests: the parts you touch while coding, everything once before a pull request

Status: active (approved by me). Reason: a full run took about 20 minutes and was repeated without need. The cause was not the
number of tests: `settings.yaml` was parsed again at every read. It is now parsed once per content, and tests run in parallel.
Rules: [AGENTS.md](AGENTS.md#when-to-run-which-tests). No script that picks tests from the changed files: most tests share the
database code, so it would pick nearly all of them. Talk about it again when a full run takes more than 5 minutes. AI quality and
production checks stay apart from software tests.

## 2026-12-28 | E1a: comparisons of different lengths are never mixed

Status: active (my instruction; in #91, not merged).

Daily, weekly, monthly, quarterly and yearly comparisons stay apart in the digest, the export and Decision Desk. An unclear
length is not guessed: it is kept as unknown, overwrites nothing and is not compared with any other.

## 2026-12-28 | E1a: a subtype never moves its parent commodity's signals

Status: active (approved after I reviewed independent research; implemented with mocks in #91, not merged; off).
A development is stored at the most specific product level. It may be listed under the parent commodity to be found, but no
subtype, production input or derivative signal is ever carried or weighted into the parent's signals. Regional markets are
kept apart from each other; they are not subtypes. Scope: [design](docs/RADAR_EXTRACT_V4.md#3-what-code-does-with-it).

## 2026-12-28 | E1a: a name is linked across the whole document, or not at all

Status: active (my revision of the proposed "earlier paragraph" rule; implemented with mocks in #91, not merged; off).
No fixed paragraph distance. A link needs written support, one compatible candidate of the right type, and no competing one
or change of topic; when ambiguous, code abstains. Explicit mention, coreference, implicit subject and economic inference are
kept apart. The model proposes, code checks. An unresolved case is kept and not put to me.
Also approved (implementation choices): a name written only after the passage is not linked back; an implicit subject needs a
single candidate in the whole post; a title can be the support; only candidates code knows (tags, the Eye's list, the model's
answer) can compete.
Scope: [linking](docs/RADAR_EXTRACT_V4.md#4-linking-a-claim-to-a-name-written-elsewhere).

## 2026-12-28 | E1a: `extract.v4`, the model says what changed and whose measure it is

Status: active (asked for by me; implemented with mocks in #91, not merged; off). Better meaning without a growing pile of
word rules, after two real runs (15 articles): the model says how the measure moved, its product, market and comparison, and
whether each asset's own measure changes; code derives and counts from those answers. No second AI call.
Scope: [design](docs/RADAR_EXTRACT_V4.md).

## 2026-12-28 | `radar.v2` integration: news first, automatic sync off, $0

Status: active (approved; merged; migration 0002 and the combined Worker applied to Cloudflare on 2026-12-28 by my
approval; sending off). Reason: what the enrichment found should
reach the frontend without ever putting the news copy, privacy or the free limits at risk. Scope:
[integration and rollout](docs/RADAR_EXPORT_V2.md#integration).

- `radar.v2` goes only after a successful, complete `radar.v1` synchronization.
- Automatic synchronization is off by default (`radar.enrich_sync.enabled` and `after_sync` both `false`).
- Permanent: Cloudflare Free plan and $0 additional spending; no paid AI call; no portfolio data, raw article body or
  quotation is exported.
- Production changes, deployment, remote migrations, Hermes and scheduling each need their own approval.

## 2026-12-28 | Price signals stay in separate columns (permanent)

Status: active. Observed price movements, supply-driven pressure, demand-driven pressure, forecast-based signals and
hypothetical economic implications are kept apart. **They are never combined into one directional score without my explicit
later approval.** Inventory drivers have their own column too (my list does not name them, and putting them under supply or
demand would be a guess). Reason: a movement that was seen and an inference from a driver are different kinds of statement.
Scope: every Radar output, stored or shown; [E1a](docs/RADAR_EXTRACT_V3.md#5-claim-classes-and-price-columns).

## 2026-12-28 | Entity names resolve without me, unless it matters (permanent)

Status: active. Reason: I will not approve every new mapping by hand, and a wrong identity is worse than a missing one.

- An unambiguous name with sufficient evidence resolves by itself; a mapping validated before is reused.
- An unknown name is kept, never forced into a list. Low-impact open names wait and stop nothing.
- Only a name that is **ambiguous and** economically significant comes to me, in one periodic review list, never one
  notification each.
- Every mapping keeps its history and can be corrected.
- Ambiguous companies, tickers and subsidiaries are **never** merged automatically.

Scope: every part of the system that maps a name to an identity; first implemented in
[E1a](docs/RADAR_EXTRACT_V3.md#4-unknown-and-ambiguous-names).

## 2026-12-28 | E1a: `extract.v3`, the model points and code verifies

Status: active (approved; merged as #84; off). Owner approved the narrow hybrid: the model returns the original mention, a
canonical English name, a context sentence and a development id; code checks that they exist and where, and keeps numbers,
dates, the direction table and counting. Also decided: **no new linguistic rules**; the second AI reviewer is deferred; facts,
forecasts, allegations and hypotheses stay apart; an unknown name is kept, never forced into a list; `v2` stays readable;
subscription consumption is an evaluation measure. Implementation approved the same day with synthetic fixtures and mocked
answers only: no model call, Hermes, production access or deployment. Reason: the rule code was growing into language
processing. Scope: [design](docs/RADAR_EXTRACT_V3.md).

## 2026-12-28 | E1a: deterministic quality rules after the first live run

Owner approved, after the root cause analysis of Run #2434: offline replay; Turkish names matched as whole words; movement and
negation checks; only **confirmed** signals are counted (forecasts, allegations, plans and capacity are kept apart, which
supersedes counting planned claims); bare statements open no event; infrastructure failures use no try. After the independent
review of #83: an entity is counted only when the claim's passage or its clear surroundings support it. Evidence is never
rewritten and acceptance rates are not a target. No schema, prompt or setting change. Scope: [E1a](docs/RADAR_ENRICHMENT.md).

## 2026-12-27 | E1a: Codex CLI is the subscription executor

Status: active (approved; pull request open, not merged; off). Reason: the Air's Codex CLI is logged in with my ChatGPT
subscription, so enrichment needs no separately billed API. Scope: [Codex executor](docs/RADAR_CODEX.md).

- **Path** Python prepares batches, `codex exec` analyses, Python checks and writes, Hermes schedules later.
- **Model** `gpt-6-sol`, effort `medium`, both set explicitly; to be verified on the Air. No default model is used.
- **Limits** a limited run stays on its own articles; model calls per run are capped (independent review).
- **Never** a paid API fallback, an automatic credit purchase or a handled login token. A reached limit pauses.
- **Gate** no real call until it is confirmed that this use of the subscription is allowed (`codex.usage_confirmed: false`).
- **Unchanged** the DeepSeek jobs in production.

## 2026-12-27 | E1a: enrichment engine, provider-independent, no paid fallback

Status: active, except the impact rules: superseded by "Eye collects, Radar structures" (2026-12-29), they move to Agent 5.
Approved; pull request open, not merged. Reason: a news item should say what changed, for whom and on what
evidence, without uncontrolled spend. Scope: [E1a](docs/RADAR_ENRICHMENT.md), local tables only.

- **Built** extraction, code checks, events, impact rules (price-pressure table and group hypotheses approved), reports,
  evaluation. Tested with a fake model; no paid call.
- **Executor** the engine does not depend on a provider. Subscription execution (Codex) is wanted where officially supported,
  so that it adds no API charge; no separate OpenAI key is assumed. A reached limit pauses the work. No paid fallback without my
  explicit yes. Switched off: `radar.enrich.enabled: false`, `executor: none`.
- **Budget** one ceiling `radar.ai.monthly_max_usd: 10` for all of Radar's paid AI (replaces `radar.translation.monthly_max_usd`).
- **Not included** publishing, evaluation (E1b) and running on real articles (E1c): each needs its own go-ahead. The
  subscription executor is the entry above.

## 2026-12-27 | No Turkish translation of news summaries

Status: active. Reason: I read English. Scope: Daily Radar.

- Turkish headlines stay; the English summary is shown and searched as it is; the page stays Turkish.
- `radar.translation.enabled` stays `false`; a missing translation is not missing data. The AI budget is for analysis.

## 2026-12-27 | P2.2 package E: prepare the scheduled sync

Status: active (approved; pull request open, not merged). Reason: the daily screens are only useful if the cloud copy follows
each scan, and a late or failed scan must not look like a quiet day. Scope: [preparation only](docs/RADAR_SYNC.md#scheduled-sync-package-e).

- **Job** separate from the Eye, 07:45, 13:45 and 20:45; a scheduled run waits at most 45 minutes for a running pass.
- **Batch** `radar.batch_size` is 5 for every sync.
- **Page** shows scan freshness and sync freshness separately and tells "no new post" from a failed or missed scan; the UI
  design is approved.
- **Not included** merge, deploy, enabling sync, adding the Hermes job, any Cloudflare change. The running first fill is not
  touched.

## 2026-12-27 | P2.3: build the read API and the daily screens

Status: active (merged in decision-desk#95 and deployed without the database). Reason: the design is approved and the screens can be built and
tested while the first fill runs. Scope: P2.3b and P2.3c. [Design](docs/RADAR_READ_API.md).

- **Screens** the approved prototype's layout; a field nothing produces yet shows "—".
- **Backfill** the remaining first fill uses 5 records per batch.
- **Roadmap** event grouping, direction, macro, themes, Turkish summaries and scan slots stay listed until each is built.
- **Not included** deploy, merge, the production D1 binding, scheduled sync and paid AI: each needs its own go-ahead.

## 2026-12-27 | P2.2: dev switched off, production prepared on the Air

Status: active (approved). Reason: I want Radar running on the Air, not a second environment. Scope: P2.2.
[What exists](docs/RADAR_SYNC.md#what-exists).

- **Dev** host name detached and token disabled; database, Worker and Access application kept idle. Nothing deleted.
- **No rehearsal** the first real run is on production; the D1 copy can be rebuilt from the Air.
- **Production order** database and Worker without an address, then my token on the Air, then Access, then the host name.
- **Not included** updating the Air, turning sync on and the first fill: each needs its own go-ahead.

## 2026-12-27 | P2.2 package B: Workers Free confirmed, dev resources only, no address before Access

Status: active (approved; dev resources made). Reason: nothing should be reachable before something guards it, and nothing is
made before it is needed. Scope: P2.2 package B. [What exists](docs/RADAR_SYNC.md#what-exists).

- **Plan** Workers Free, read by the owner in the dashboard. Replaces "Plan unknown" below.
- **Dev first** (superseded by the entry above) `radar-dev` and `radar-ingest-dev` only; production resources later.
- **No address yet** the host name moves from package B to package C and is attached after the Access application.

## 2026-12-27 | P2.2 synchronization: design, phase boundaries and limits

Status: active (approved; package A merged in #77). Reason: the sync must be safe to repeat, unable to damage the cloud
copy by mistake, and unable to cost money. Scope: P2.2 only. [Protocol](docs/RADAR_SYNC.md) ·
[phases](docs/DAILY_RADAR_PLAN.md#8-p2--private-feed-approved-architecture).

- **Boundaries.** P2.2 is synchronization only; the read API and the page are P2.3. This replaces the earlier split. P2.2
  goes in packages A (local code and tests), B (resources), C (credentials), D (controlled first sync), E (activation), each
  with its own go-ahead.
- **Plan unknown** (superseded by the package B entry above). Treat the Workers subscription as UNKNOWN and design for the
  free limits. No Cloudflare resource until it is confirmed. $0 stays mandatory.
- **Worker code** lives in this repository, `cloud/radar-ingest/`, next to the contract.
- **Writing** needs an Access service token; the Worker checks Access's signed token again.
- **Hosts** `radar-ingest.truecost.lol` and `radar-ingest-dev.truecost.lol`.
- **Deployment** by hand through the Cloudflare connector, each step approved; no automatic build from Git.
- **Schema** includes the entity index table from the start.
- **Limits** 25 records a batch · 20,000 rows a day on the Air, 25,000 in the Worker · 350 MB · reads under 500,000 a day
  (P2.3). The write limits hold to about three times today's volume and must be raised deliberately for ten times.
- **Safety** a sync is complete only after a commit; only aged records are removed, a repair by hand at most 1 in 20 a day;
  the two copies are compared weekly.
- **After the review of #77** a completed sync cannot be changed; a batch sent again counts once; the daily limits are taken
  in the same transaction as the writes, not from an earlier read.
- **Turkish** the first sync carries the English sentences; translation is switched on later, on its own approval.
- **Secrets on the Air** by screen sharing or SSH if set up, else in person. Never through Telegram or chat.

## 2026-12-27 | P2 private feed: Workers + D1, and Cloudflare costs $0

Status: active (approved; P2.1 merged in #76, not deployed on the Air). Reason: news must reach the private site without a Git push or
a frontend deploy, and incrementally. Scope: the Daily Radar feed only; the weekly export does not change.
[Architecture, phases, safeguards](docs/DAILY_RADAR_PLAN.md#8-p2--private-feed-approved-architecture) ·
[radar.v1](docs/RADAR_CONTRACT.md).
- The Air's SQLite stays the source of truth; D1 is a disposable 90-day copy.
- The Cloudflare budget is permanently $0 a month: no paid plan, no paid feature.
- No portfolio data and no article body leaves the database. A Turkish sentence is made once and stored.
- P2.1 is local code and tests with a stand-in model. P2.2 and P2.3 each need a separate go-ahead.
- Confirmed after the independent review: the Turkish text is a translation of the Eye's English sentence; a model or prompt
  change does not translate stored sentences again; Radar's AI ceiling is $10 a month and the program-wide budget is unchanged;
  translation stays off by default.

## 2026-12-27 | P1.1 recovery of incomplete and failed processing

Status: active (approved, reviewed, merged in #74 and deployed 2026-12-27. First live recovery pending). Reason: what P1 made visible should be completed
once the cause is gone, without hiding what happened. Scope: cut and empty articles, summaries, company extraction, tag classification,
Inbox lines. [As built](docs/DAILY_RADAR_PLAN.md#7-p11--recovery-as-built).
- Only what P1 recorded is taken up; no backfill and no reprocessing of older ambiguous records.
- Original text is kept; recorded outcomes are never rewritten; a later success is added beside them.
- At most three retries per item and stage, counted persistently, then marked exhausted.
- Existing page limit, pauses, access blocks, models and the monthly AI limit apply.
- Added after the independent review: a paywall answer pauses that site's recovery until a newer full page from it; waiting uses no try.

## 2026-12-27 | P1 Eye scan audit policy

Status: active (merged in #73, deployed 2026-12-27; first scheduled scan acceptance pending). Preserve evidence of partial coverage without noisy success alerts or additional requests to blocked sites. Keep sanitized scan and item history indefinitely. Retry transient network failures on the next scheduled pass only. Retain truncated items for recovery after login is restored. Even one unreadable item warrants one consolidated warning per affected pass. Routine successes belong in the evening digest. Later Hermes integration will provide read-only /tarama, /tarama 7 and /tarama_hata. No manual scan command. [Scope and handoff](docs/DAILY_RADAR_PLAN.md#p1-handoff).

Added at implementation approval, 2026-12-27. Reason: the records must never claim more than was observed. Scope: P1 only.
- A pass is called scheduled only when its command says so (`--scheduled`, `--slot HH:MM`); otherwise the trigger and slot stay unknown.
- Which new addresses each scan saw is kept exactly, for every scan including guard-tripped ones, without repeating the address records.
- New records hold an address as a hash plus scheme, host and path only; no query text and no error text.
- Unrecorded processing is unknown; a failure is never counted as success.
- Three behaviour fixes: a repeated sitemap address is read once; an unparseable page no longer blocks later pages; an empty post body is reported.
- Two processes upgrading the database at once must be safe.
- P1 excluded recovery. P1.1 added it as recorded above. Hermes scheduling remains unchanged.

Added after the independent review, 2026-12-27. Reason: a report must not read as better coverage than was proven. Scope: P1 report.
- An unlabelled pass never counts as scheduled coverage; confirmed, unlabelled and unknown are reported separately.
- Each day counts a new address once across its scans, apart from how many scans saw it or how often it was tried.
- Only a page read with its text is a success. `gone`, `glossary` and `skipped` close an address without collection. A later attempt
  ending cut, empty or failed resolves nothing.

## 2026-12-27 | Make daily news coverage auditable before weekly discovery

Status: active (design sequence only). Silence cannot distinguish an empty feed from a missed run. Start with a private, offline Decision Desk prototype using existing news. Keep Eye as collector, show evidence and reconciliation in Daily Radar, then evaluate weekly Research and independent review. [Plan and acceptance checks](docs/DAILY_RADAR_PLAN.md). No production, budget, scheduling or trading changes approved.

## 2026-12-21 | Yahoo index levels are not interest rates

Status: active; implementation proposed.

Owner approved fixing the nightly price validation failure. Yahoo caret-prefixed equity indexes (including ^GSPC and ^IXIC) must follow the existing equity/index-level validation, not the rate ceiling. The known Treasury yield symbols ^IRX, ^FVX, ^TNX and ^TYX retain rate checks; a new yield symbol must be explicitly classified. No extra data requests, formula changes, database edits, backfill, archive changes, or change to the weekend, holiday and completed-session rules.

## 2026-12-20 | Telegram analysis response

Status: active; implementation merged in PR #70, full test and live acceptance pending.

Owner approved a structured company-card response: tracking status, thesis status and audit result separately; eight existing indicators with valuation separated, warnings, saved thesis and break conditions with their audit marks, moat, changes compared with the previous fundamental entry, source periods and Decision Desk link. A confirmed analyze reply also shows the current run's recorded AI cost (unknown or estimated if applicable). An AI warning explanation carries its own reading verdict if recorded, otherwise it is marked not audited. The reporting command must retain every section; Hermes forwards all its output verbatim, in numbered parts if needed, instead of replacing it with a summary. The code does not change calculations, saved cards, audits, models, exports or scheduling.

## 2026-12-20 | Reading audit receives computed figures

Status: active scope decision; implementation on `fix/reading-audit-figures`, not merged.

Owner approved A2. The reading auditor gets a compact OUR FIGURES block from figures already computed for the analysis. A code-computed ratio need not appear word for word in the filing; it is checked against the block line with the same scope, period and unit. Qualitative claims still need a filing quote. A compound claim passes only when every part is supported. Missing or mismatched figures are `not_found`; a same-scope contradiction is `fail`. A quote must be copied from the filing or from OUR FIGURES. OUR FIGURES is not an independent raw-data audit. Out of scope: formulas, figure audit, debt rules, thesis and sell gates, sampling, export, valuation and Decision Desk.

## 2026-12-20 | Git work stays off the production folder

Status: active.

Owner approved. The production folder stays on `main`. Development uses a separate worktree and branch. Air development needs explicit permission. A finished change is offered as a pull request; merge waits for the user's approval. After merge, tests are rerun and the branch and worktree are removed. Hermes updates production. If `gh` is missing, the pull request is opened on GitHub or its link is given. This replaces the earlier local `--no-ff` merge and the "no pull requests" rule.

## 2026-12-20 | Reading audit receives the filing evidence

Status: active scope decision; implementation on `fix/reading-audit-evidence`, not merged.

Owner approved A1 after the WMT run 2146 review: six facts that are in the 10-Q never reached the reading auditor, because claim words were cut to the alphabetical first 60, every item shared one excerpt budget, and a verified quote's own paragraph was not always included. Scope: reading audit only. Remove the 60-word cut; always send the paragraph of each verified quote with its section heading; for a 10-Q send Item 2 MD&A once, without treating the table of contents as the section; if MD&A cannot be found, or the filing is a 10-K, fall back to keyword excerpts. Do not send a full 10-K. Keep the word-for-word quote check, the AI call count, figure audit, debt rules, thesis and sell gates, sampling, formulas and export. Out of scope: A2, passing computed KPIs to the auditor.

## 2026-12-19 | Thesis check: shared scope rule, audited reason, unconfirmed claims marked

Status: active scope decision; implementation on a review branch, not merged.

Owner approved P1–P4 after the WMT pilot, where the thesis check read the Sam's Club segment's −31 bp gross profit rate as a company-wide fall against the consolidated +44 bp, and its reason reached the card and Telegram unaudited. (1) One scope / period / unit rule (`shared/auditor/cards/scope.md`) used by the figure and reading cards, the thesis check and the drop-alert check. (2) Filing excerpts start with their section heading in brackets. (3) The thesis check's reason is an item of the reading audit. When the audit does not run or does not pass, an unverified claim is never presented as a fact and never changes the thesis status in either direction: the status stays at the last audited status of the current thesis (intact for a new thesis); the model's raw answer stays on the card as the audit trail. An unconfirmed break therefore no longer leads to a new thesis-based sell suggestion, even if the earlier audited status was broken. Independent grade triggers remain subject to their own sell audit. (4) Thesis reasons and breaks are marked with their audit result in Telegram (mark, not hide). Out of scope: checking thesis numbers against our computed figures (P5).

## 2026-12-19 | Portfolio USD/TRY reads TCMB from 1 September 2026

Status: active. Merged (`79ccc46`).

Owner approved: from 2026-09-01, gold, BES and BIST-in-$ calculations read TCMB `USDTRY.TCMB` (TL per USD). Earlier days keep Yahoo `TRY=X`. A missing TCMB day uses the previous valid TCMB rate. After 2026-09-01 Yahoo is not used as a fallback; if no TCMB rate exists, the command refuses. Conversion direction is unchanged. Raw Yahoo rows, stored `other_assets.usdtry` and snapshots are not rewritten. Other FX series, TÜFE and gold `GC=F` prices are unchanged. Owner report the same day: the Hermes 08:00 TCMB job is already registered; this change did not add a job.

## 2026-12-19 | GC=F gold: completed daily close only

Status: active. Merged (`794ebf6`).

Owner decided: Yahoo `GC=F` stays the source (no new API, no COMEX feed, no hourly prices). The ten-year history loaded on 2026-10-29 is not touched. A day is written only once its New York day is over (the nightly job at 03:00 Turkey time is 19:00–20:00 in New York, after the 18:00 reopen, so the same day's bar is an evening price; 42 of 48 rows written that way differed from Yahoo's final close, 4 of 4 written a day later matched). No row on weekends or on US market holidays, computed by rule (checked against ten years of Yahoo data, 92 of 94). Missed days may be filled. Past errors from the nightly job (from 2026-10-07) are corrected through `price_corrections`, raw rows kept: 42 closes to Yahoo's final value, 9 weekend bars and 2026-11-26 voided. Source archiving is unchanged. GC=F only: other symbols, scheduled jobs and methodology are unchanged.

## 2026-12-19 | USD/TRY from TCMB (EVDS TP.DK.USD.S)

Status: active. Merged in #64 and the follow-up (`35ace6d`). The later switch of portfolio, BES/gold and BIST-in-$ calculations is recorded above.

Owner approved TCMB's indicative forex selling rate (`ForexSelling`, EVDS series `TP.DK.USD.S`) as the USD/TRY source, fetched with the existing EVDS key in one date-range query. Reason: Yahoo `TRY=X` had weekend-dated rows and missing Fridays in September–October 2026. Rows are dated by the day the rate is valid (EVDS' own dating: day D holds the table published on the previous bulletin day), not the publication day. Stored as a separate symbol `USDTRY.TCMB`; Yahoo `TRY=X` history stays untouched. History scope: 2026-09-01 … 2026-12-18. No row for weekends or holidays. Not decided at the time: switching portfolio, BES/gold or BIST-in-$ calculations from `TRY=X`, and registering the 08:00 job.

Follow-up, owner request the same day: each EVDS answer is kept in the source archive and linked to the rows it produced, and a day that fails validation must never be skipped for ever because later days were stored (later days wait until it passes).

## 2026-12-19 | Matched local archive backup and explicit consumption

Status: active scope decision; same unmerged source-archive review branch.

Owner requested a simple archive backup/restore path and a correction separating successful observation from actual analysis use. Preserve the existing nightly DB backup and its existing destination/retention; add only a manual offline-local DB-plus-referenced-objects bundle, validated before restore to a new local data directory. No new cloud destination, automatic upload, schedule or production run is approved. Successful `record()` and verified `read()` are not consumption; `source_uses` is appended explicitly at calculation, quote-validation and AI-input handoff boundaries. Reuse links original observation IDs without inventing fresh fetches. No financial, price validation, prompt, UI, export or schema change. Network-bound legacy tests remain blocked if no already-permitted environment exists; do not relax the host policy or add infrastructure. Details and recovery limitations: [SOURCE_ARCHIVE.md](docs/SOURCE_ARCHIVE.md).

## 2026-12-19 | Local SEC/Yahoo source provenance

Status: active scope decision; implementation stays on a review branch until the owner approves merge.

Owner approved a one-time isolated development exception on the Air and a separate branch push, not a main merge or production migration. Retain only inputs the existing SEC/Yahoo flows actually receive, compressed under local DATA_DIR, with content deduplication and separate observation/use metadata linked to runs and Git revision. Preserve the current financial/price/history tables and all financial formulas, grades, prompts and UI. Library data must not be labelled raw HTTP; database, injected and archive reuse must not be presented as fresh fetches. No extra provider requests, new server/service, paid verification calls, or archive/private fields in company export. Deployment and rollback require separate owner action. Details: [SOURCE_ARCHIVE.md](docs/SOURCE_ARCHIVE.md).

## 2026-12-19 | Auditor scope matching and FCF period in Telegram

Status: active.

Owner approved. Reason: the auditor mixed a Walmart consolidated margin (+44 bp) with the Sam's Club segment margin (−31 bp), and the Telegram reply showed the FCF yield without its period. Scope: the figure and reading rule cards require matching scope, period and unit; missing same-scope evidence is `not_found`, a same-scope contradiction is still `fail`. The Telegram `card` and `analyze` replies show the FCF yield period from `fcf_window.latest_basis` and `latest_end`. No change to formulas or the export schema.

## 2026-12-20 | Public card schema 7: valuation and missing-data provenance

Status: approved design; producer implemented, production acceptance pending.

Deploy the backward-compatible Decision Desk reader first ([#81](https://github.com/jansoganci/decision-desk/pull/81)), then switch new card exports to schema 7. Preserve schemas 1–6 and all finalized weeks. Carry the exact PEG calculation's start/end dates, raw and capped growth, the selected FCF period and average fiscal-year endpoints, and closed missing-value reason codes where the calculation can establish them. Do not infer metadata for older cards. No formula, grade, audit gate, private portfolio or user-note changes. The producer and reader must validate the same synthetic fixture and reject unauthorized fields. Refresh and publish only after separate owner approval and live reader acceptance.

## 2026-12-19 | Yahoo final fixes (supplements the Yahoo data quality decision)

Status: active.

Owner approved after the independent verification. Reason: four gaps found where a wrong number could pass silently. Scope: (1) the price-correction command runs, `--dry` is read-only and refuses an old database instead of upgrading it, and a session that has not closed is never corrected, even if a row for it is stored; (2) the share count must be dated on or before the price day, else the ratios stay empty (`shares_after_price`); (3) a split or unverified event between the count's date and the price day withholds the ratios (`shares_before_split`), whatever Yahoo's quote says; a verified distribution does not; (4) a price or exchange rate without a currency is not assumed to be dollars (`price_currency_unknown`, `fx_currency_unknown`). No ticker is named. The count is never multiplied by a split ratio. Not done: historical valuation engine, new identity checks.

## 2026-12-19 | Yahoo data quality

Status: active.

Owner approved: keep Yahoo for prices; SEC stays primary for statements. One valuation date per card; market value = close times filed shares, never an undated Yahoo cap. FX carries its date (at most 4 days old). `prices` stays append-only with a corrections table and an effective view. Corporate actions are classified by share counts, not by ticker. Adjusted FCF yields use the latest TTM (else fiscal year) and a strict three-year average. Growth across a verified spin-off is withheld. Export schema 6 is approved.

Scope: valuation metrics only. Grades, Lynch types and other KPIs are unchanged.

## 2026-12-18 | Finance leases in total debt

Status: active. Supersedes the first-complete-group rule and the blanket lease exclusion in the [roadmap](docs/YOL_HARITASI_v2.md).

The owner approved including finance lease liabilities once. Use same-date, same-currency inclusive US GAAP balances before standalone debt, reconcile the current portion and add separate finance leases only to exclusive amounts. Exclude operating leases, payables and undiscounted future payments. An unresolved finance lease conflict leaves a gap with a data check. IFRS general lease liabilities do not identify a separate financing amount. No issuer overrides. Stored card history stays unchanged.

## 2026-12-18 | Eight indicators and saved research in company replies

Status: active. Supersedes the reply format of "Explain KPIs in command replies" (below).

The owner approved a mobile summary for read-only `card` and confirmed `analyze`. All 23 indicators stay in the existing comparison and export. Show three-year revenue and EPS growth, operating margin, after-tax capital return, three-year cash conversion, net debt over average adjusted FCF, P/E and latest adjusted FCF yield. Label the selected trailing or fiscal period and the price date. Do not fill gaps from grading measures.

Show the dated customer and moat assessment, evidence status, investment reasons, three break conditions, review, open warnings, saved explanations and audit results. Use Turkish headings and keep the original answers. Reading a card needs no new model call. Keep the dated research on cards without a comparison series. Long replies come in numbered parts, and operational questions stay on the confirmed analysis only.

## 2026-12-18 | End-to-end audit runs on the Air

Status: active (scope decision). The audit has started (owner, 2026-12-19) and the owner is using the app actively during testing. The audit report stays on the Air and is not committed.

The owner moved the 11-stage audit to the MacBook Air, where the production database, company cards, Hermes and the running system live. Scope: 11 stages, 59 control groups, 23 indicators and the Buffett checks. Eight Air checks were added: an isolated database copy, card consistency, saved answers, stored indicators, real exports, Hermes and scheduled jobs, the running code versus GitHub main, and reopening blocked checks. Documents: `docs/audit/`. Production code, the production database and real cards stay unchanged by the audit.

## 2026-12-18 | Explain KPIs in command replies

Status: partly superseded. The reply format is replaced by "Eight indicators and saved research in company replies". Still active: the agent knows the 23 [Decision Desk indicators](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md), and missing values stay distinct from zero, grading measures and audit verdicts.

The owner wanted the agent to report these indicators with names, periods, units and available values, using saved comparison figures, the dated moat assessment and dated valuation ratios, and to keep existing warnings.

## 2026-12-16 | Exchange calendar dates

Status: active.

Resolve each price, dividend and split timestamp using the exchange time zone on that date. A single offset for a multi-season series shifted historical observations by a day. Keep the offset fallback for old responses without a time zone. Reject an invalid named zone. Keep original amounts and the existing ledger. No issuer-specific date exceptions; unavailable consolidated metrics stay blank.

## 2026-12-16 | Share records after the Air replay

Status: active.

Proxy compensation summaries can round prior profits. A DEF 14A or its amendment cannot override the financial statements used for share units. Keep the checks on conflicting and amended financial statements.

The distributions of [GE HealthCare](https://www.sec.gov/Archives/edgar/data/40545/000119312523001157/d431727d8k.htm) and [GE Vernova](https://www.sec.gov/Archives/edgar/data/40545/000004054524000097/gevoluntaryfinancials-exve.htm) delivered shares of separate companies. Exclude only a matching issuer, market date and factor from parent share calculations. Keep raw market events and the 2021 reverse split. Grading thresholds are unchanged.

## 2026-12-16 | Common earnings and comparable shares

Status: active. Supersedes the earlier total-net-income denominator for P/E and the whole-number-only split restriction.

The owner approved six financial corrections after the second audit and the isolated Air run:

- Recognize confirmed 3 for 2, 4 for 3, 5 for 4 and 6 for 5 splits and their reverses when filing dates and counts agree. Avoid double adjustments and withhold ambiguous results.
- Reconcile diluted EPS with the same filing's diluted common income first. A common or parent profit proxy must agree with reported EPS. Allow limited rounding of million-unit inputs. Conflicting data stay unavailable.
- Use positive earnings available to current common shares for P/E. The net profit series for other measures, the PEG dates and 25% cap, and grading thresholds are unchanged.
- For comparison returns only, recover missing pretax profit from matched net income and tax when periods and accounting scope agree. Keep the original filing series and scoring independent.

## 2026-12-16 | Verify financial data before UI work

Status: active.

A split can make plausible per-share growth wrong. Verify source periods, diluted share units and calculations first, then validate how the numbers are presented. Frontend design waits for both. Scoring and existing valuation rules stay as they are.

## 2026-12-16 | Company comparison

Status: active.

Select metrics with the owner one at a time before changing calculations or the export. Build the backend after selection, then design the UI in Decision Desk. This avoids building fields only because a mockup showed them.

[Decision Desk's decision log](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md) owns the eight approved categories and individual display choices. Record local computation and export decisions here. Display approval alone does not change scoring or allow private data in exports.

Earlier analysis rules remain in the [roadmap](docs/YOL_HARITASI_v2.md).
