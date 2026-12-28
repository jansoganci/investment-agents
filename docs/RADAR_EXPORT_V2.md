# Radar enrichment export — `radar.v2`

What the AI enrichment found, projected into the cloud copy for the frontend. News itself stays `radar.v1`
([RADAR_CONTRACT.md](RADAR_CONTRACT.md), [RADAR_SYNC.md](RADAR_SYNC.md)); `radar.v2` only adds beside it.

**State (2026-12-28): on Cloudflare, sending off.** The D1 tables are on `radar-prod` and the combined Worker is deployed
([rollout](#rollout) steps 2 and 3). The Air runs `c767087` with database step 26. No v2 data has been sent. Both
switches are off and Decision Desk has no binding.

Sections: [Rules for the frontend](#rules-for-the-frontend) · [Tables](#tables) · [Records](#records) ·
[Queries](#queries) · [Synchronization](#synchronization) · [Switches and commands](#switches-and-commands) ·
[Cost](#cost) · [Limitations](#limitations) · [Integration](#integration) · [Preflight](#preflight) · [Rollout](#rollout) ·
[Rollback](#rollback) · [Tests](#tests)

## Rules for the frontend

1. **Never add columns together.** A signal sits in exactly one `family`. A commodity has no single "direction".
2. **Facts and non-facts stay apart.** `counted = 1` only for the five families of facts.
3. **No record is not "neutral".** An article without an `analyses` row has not been analysed.
4. **`stale = 1`** means: what is shown comes from an older version of the article or of the prompt.
5. **Join on the article id:** `analyses.article_id` = `event_articles.article_id` = `items.id`. Always `LEFT JOIN` from
   `items`; a `radar.v2` id may be ahead of or behind `items` for one sync.
6. **Filter by the window** (`day >= enrich_syncs.window_from`). After a busy day, expired rows can wait for the next sync.
7. **Show how fresh it is** from the newest completed `enrich_syncs` row: `completed_at` and `health`.
8. There is **no text** of a post: no quotation, summary, title or body. Titles and links come from `items`.
9. **One entity can have two rows in one family**, with different directions, when claims about different markets, products
   or periods disagree ([`extract.v4`](RADAR_EXTRACT_V4.md#3-what-code-does-with-it)). Show each row with its own claims; do
   not keep only one and do not add them up.
10. **Read the scope codes in `flags`** before comparing two claims: `scope_subtype` / `scope_input` / `scope_derivative`,
    `scope_market_<region>` (`scope_market_other`: compare with nothing) and `scope_vs_<comparison>` (`previous_day`,
    `previous_week`, `previous_month`, `previous_quarter`, `year_earlier`, …; `scope_vs_previous_period` is a length the
    post does not say: compare with nothing). Claims of different codes neither oppose nor contradict each other, and a claim of a product says nothing about the whole commodity.

| `family` | Means | Counted |
|---|---|---|
| `observed` | a price that was seen to move | yes |
| `supply_pressure` | what a supply driver does to the price | yes |
| `demand_pressure` | what a demand driver does to the price | yes |
| `inventory_pressure` | what a stock change does to the price | yes |
| `reported` | another reported figure (volume, revenue, a company's selling price …) | yes |
| `forecast` | somebody expects it | no |
| `hypothesis` | the rules infer it for a group (`group:producers:copper`), or for an asset the post only exposes | no |
| `unconfirmed` | planned, alleged, capacity talk or not confirmed | no |

`direction`: `positive`, `negative`, `neutral`, `mixed`, `unknown`. `mixed` and `unknown` are answers; show them as such.
`confidence`: `low`, `medium`, `high`, as the impact rules give it. There is no score and no percentage.

## Tables

D1, [`cloud/radar-ingest/migrations/0002_enrichment.sql`](../cloud/radar-ingest/migrations/0002_enrichment.sql) (applied to `radar-prod`
on 2026-12-28).

| Table | One row per | Key | Read it for |
|---|---|---|---|
| `events` | unique development | `id`; index `(day, id)` | the event list; `body` is the event record |
| `event_articles` | article in an event | `(article_id, event_id)`; index `event_id` | article → events |
| `event_entities` | entity of an event | `(type, key, day, event_id)` | entity → events, newest first |
| `signals` | signal of any record | `(entity, family, day, owner_id, n)`; index `owner_id` | the board per entity |
| `analyses` | article that was taken up | `article_id` | status, freshness, what belongs to no event; `body` |
| `enrich_syncs` | sync | `sync_id` | how complete and how fresh the copy is |
| `enrich_batches` | batch | `(sync_id, batch_id)` | internal |

`signals.owner_id` is an event id (`ev_…`) or an article id (64 hex). `meta` gets `enrich_schema_version`, `enrich_epoch`,
`enrich_watermark`, `enrich_paused`.

## Records

A complete synthetic example, built by the real projection:
[consumer_example.json](../tests/radar/export_v2/fixtures/consumer_example.json) (`batches[].events`, `batches[].analyses`,
`commit`). It shows seven of the eight families (all but `demand_pressure`) and a flagged claim.
Rewrite it with `uv run python -m tests.radar.export_v2.example`.

The shape is closed: exactly these fields, in this order. Validators: `shared/radar/export_v2/contract.py` and
`cloud/radar-ingest/src/enrichment/contract.js`; shared cases in `tests/radar/export_v2/fixtures/contract_cases.json`.

**Event** (`events.body`)

| Field | Content |
|---|---|
| `id` | `ev_` + 20 hex |
| `day`, `first_day` | newest and oldest article day in it |
| `first_article_id` | the article that opened it; `null` once that one left the window |
| `confidence` | the strongest of its counted signals (of all signals when none is counted) |
| `uncertainty` | `articles`, `sources` (of the whole event); `counted_signals`, `uncounted_signals`, `flagged_claims` (of what is listed); `truncated` |
| `articles[]` | `article_id`, `relation` (`first`, `development`, `same_report`, `related`), `decided_by` (`code`, `model`, `user`) |
| `related[]` | other event ids |
| `entities[]` | `type` (`company`, `commodity`, `sector`, `region`), `key`, `label`, `role`, `evidence` |
| `claims[]` | references: `claim` (number), `article_id`, `kind`, `attribution`, `state`, `reading`, `effect`, `cause`, `metric`, `change`, `happened_on`, `verdict` (`accepted`, `flagged`), `flags` |
| `signals[]` | `family`, `entity`, `metric`, `direction`, `status`, `counted`, `basis`, `via`, `confidence`, `claims[]` |
| `rules_version`, `analyzed_at` | which rules built the signals; newest analysis in it |

**Analysis** (`analyses.body`)

| Field | Content |
|---|---|
| `article_id`, `day` | as in `items` |
| `status` | `analyzed` · `waiting_link` (analysed, a claim has no event yet) · `failed` · `no_text` · `pending` |
| `stale` | the newest attempt read another input or prompt than the answer shown |
| `analyzed_at`, `attempted_at` | UTC; `null` when there is none |
| `article_kind`, `prompt_version`, `schema_version` | of the answer shown |
| `counts` | claims `accepted`, `flagged`, `rejected` |
| `events[]` | the events this article is in |
| `entities[]`, `claims[]`, `signals[]` | as above; `claims` and `signals` only for what is in **no** event (for example a price that only moved) |
| `truncated` | a list was cut at its limit |

A claim is in an event record or in an analysis record, never both. So counting `signals` rows counts no claim twice.

**A record is closed over itself**, also when a list was cut (`truncated`), and both validators refuse one that is not:
every signal has at least one claim, all of them in `claims[]`; its `entity` is in `entities[]` (for `group:…:copper`,
`commodity:copper` is); every claim's article is in the event's `articles[]`; the signal and claim counts match the lists.
Limits: 100 articles, 20 related events, 40 entities, 100 claims, 60 signals, 100 events an analysis.

**Health** (`enrich_syncs.health`): `last_analyzed_at`, `analyzed`, `waiting_link`, `failed`, `no_text`, `pending`,
`not_analyzed`, `paused_until`, `rules_version`, `prompt_version`, `schema_version`.

**Validated entities only.** An entity leaves when the claim supports it, it is settled enough to be counted and its type is
one of the four. Themes, macro items and value chains are not exported. A rejected claim or an opinion is counted in
`counts` and nothing else of it is exported.

## Queries

The read API is Decision Desk's (`/api/radar/v2/*`, its `sunucu/radar-api.js`); these show what the tables answer.
`?1` is a bound value.

```sql
-- What moves a commodity, column by column, last 7 days. GROUP BY keeps the columns apart.
SELECT family, direction, count(*) AS signals, max(day) AS newest
FROM signals WHERE entity = 'commodity:copper' AND day >= ?1
GROUP BY family, direction ORDER BY family;

-- The newest events about one entity.
SELECT e.id, e.day, e.confidence, e.body
FROM event_entities x JOIN events e ON e.id = x.event_id
WHERE x.type = 'commodity' AND x.key = 'commodity:copper'
ORDER BY x.day DESC, x.event_id DESC LIMIT 20;

-- A news list with its analysis state. NULL status = not analysed, which is not "neutral".
SELECT i.id, a.status, a.stale
FROM items i LEFT JOIN analyses a ON a.article_id = i.id
ORDER BY i.sort_at DESC, i.id DESC LIMIT 50;

-- Freshness.
SELECT completed_at, window_from, health FROM enrich_syncs
WHERE completed_at IS NOT NULL ORDER BY sync_id DESC LIMIT 1;
```

A signal of `signals` does not carry `claims`; read them from the owner's `body` (`signals[n]`).

## Synchronization

```text
Air: SQLite -> radar.v1 sync, committed as complete
          -> projection -> records that changed -> batches -> /v2/enrichment/* -> D1 -> commit
```

**News first.** Nothing of `radar.v2` is sent or repaired unless the cloud's newest `radar.v1` sync is complete
(`GET /v1/state`: its watermark is the last complete sync). A failed, interrupted, limited or paused news sync and an
unfinished first fill all keep it back. The command adds a second guard: it starts `radar.v2` only after the `radar.v1` run of
the same command completed.

Same Worker, Access service token and database binding as `radar.v1` (its `--init` must have run). Own routes, watermark,
epoch, pause switch, delivery ledger and daily write share.

| Route | Does |
|---|---|
| `GET /v2/enrichment/state` | versions, epoch, `source_id`, watermark, pause, size |
| `GET /v2/enrichment/manifest?kind=events\|analyses&after=` | ids, hashes, days (for `verify` and `repair`), 1,000 a page |
| `POST /v2/enrichment/batches` | `radar.v2`: at most 10 records, 256 KB |
| `POST /v2/enrichment/commit` | `radar.sync.v2`: closes a sync with its counts and health |

| Case | What happens |
|---|---|
| new record | sent |
| correction, reclassification, link removed, newer answer | the record is sent again whole and replaces its index rows; a record that no longer holds is removed as `retracted` |
| left the 90-day window | removed as `expired`; the Worker believes it only if the stored day is old |
| nothing changed | nothing is sent: an unchanged record has the same hash |
| the newest news sync is not complete | nothing is sent; one line says so |
| the same batch twice, or a lost answer | recognized by `batch_id`; nothing is written or charged twice |
| interrupted | what was accepted stays recorded; the next run sends the rest; the sync counts as complete only after a commit with `complete: true` |
| cloud database rebuilt | new epoch: everything goes again |
| a removal of a record this database never had | the sender stops: wrong or old database |
| order when a day's limit is short | retractions, then changes (newest day first, analyses before events), then expired |

**Backward compatibility.** No `radar.v1` table, route, contract or ledger row changes. A `radar.v1` reader sees what it saw.
A sender against an old Worker gets 404 and sends nothing; a new Worker without the migration answers 503 `schema` on the
`radar.v2` routes and serves `radar.v1` as before.

**Refusals** beyond `radar.v1`'s: 409 `retraction_limit` (more retractions in a day than 50, or a fifth of the records), 429
`write_budget`, 507 `storage_full` (only removals are taken), 503 `schema` (told at once, not retried as an outage).

**Privacy.** The sender reads the database through an SQLite authorizer that refuses article text and title, every quotation
column, the stored model answer and every portfolio table. The contract has no free-text field.
One fixed query is the exception: it hands the passage of a price observation to the wording check
([`wording.py`](../shared/radar/wording.py)) inside SQLite and gets back only reason codes (`forecast_wording`,
`allegation_wording`), so that a claim stored before that check is classified here as it is in the report. No passage is
kept or sent.

## Switches and commands

Both switches are in `settings.yaml`, `radar.enrich_sync`, and both are **off**. `radar.sync.enabled` must be on as well.

| Switch | When true |
|---|---|
| `enabled` | `radar.v2` may be sent, by hand with `enrich-sync` |
| `after_sync` | an ordinary `sync` (also `--quiet`) goes on with `radar.v2` once `radar.v1` is complete; needs `enabled` |

```text
python -m shared.radar enrich-sync --target dev|prod              radar.v1, then radar.v2
python -m shared.radar enrich-sync --target dev|prod --verify     compare the cloud with the delivery record; reads only
python -m shared.radar enrich-sync --target dev|prod --repair     radar.v1, then make the cloud's radar.v2 copy match
python -m shared.radar.export_v2 [--out FILE]                     look at what would go; no network
```

`sync --init`, `--verify` and `--repair` are `radar.v1` only. `radar.v2` needs no init of its own: it uses the database
identity that `sync --init` set.

`radar.v2` is its own job (`radar-enrich-sync` in `runs`, lock `radar-enrich-sync.lock` inside the `radar-sync.lock` of the
command). Its failure never marks the news sync as failed. With `--quiet`, an unreachable receiver is reported the third time
in a row, anything else at once.

**Recovery**

| Situation | Do |
|---|---|
| interrupted run, lost answer, a reached daily limit | nothing: the next run sends the rest |
| `--verify` shows differences | check that this is the right database, then `--repair` |
| cloud database rebuilt | `sync --init`, then `sync` (`radar.v1` first, over as many days as it needs), then `enrich-sync`; the new epoch sends everything again |
| restored or older local database | `--verify`; `--repair` removes what only the cloud has, at most 1 record in 20 a run |
| `no radar.v2 routes` | the deployed Worker is `radar.v1` only: [rollout](#rollout) step 3 |
| `schema` | migration 0002 is not on that D1 database: rollout step 2 |

## Cost

**Added Cloudflare cost: $0.** Same Worker and D1 database on Workers Free; over a limit requests fail, nothing is billed.

Measured on local D1 (wrangler 4.177.0) with **synthetic** data: 870 articles, 1,740 events (2.0 an article), one claim an
event. D1's `rows_written` and `rows_read` include index rows.

| Operation | Rows written | Charged by the limits | Rows read |
|---|---|---|---|
| new event | about 16 | 16 | about 42 |
| new analysis | 1.6 | 1.8 | 13 |
| event sent again (correction) | 23 | 30 | 63 |
| event removed | 8.5 | 16 | about 56 |
| analysis removed | 1.8 | 1.8 | about 18 |
| state | 0 | 0 | about 10 |
| manifest page of 1,000 | 0 | 0 | about 1,000 |

**A day at 87 articles** (the charged figure is what the daily limits use; corrections come on top, about 30 rows each):

| | 2.0 events an article | 3.4 events an article |
|---|---|---|
| new records, charged | 3,000 | 5,000 |
| expiry, from day 91 on, charged | 3,000 | 5,000 |
| D1 rows actually written, after day 90 | about 4,600 | about 7,600 |
| rows read | about 20,000 | about 32,000 |
| storage for 90 days | about 122 MB | about 200 MB |

3.4 comes from one production run of 5 articles (STATUS.md, run #2434), so treat it as a warning, not as a rate. The 3.4
column, and both storage figures, are extrapolated: growth was 15.5 KB an article at 2.0 events.

| Limit | Value | Free plan |
|---|---|---|
| Air, `radar.enrich_sync.daily_write_limit` | 12,000 rows | |
| Worker, `ENRICH_DAILY_WRITE_LIMIT` | 15,000 rows | |
| Worker, `DAILY_WRITE_LIMIT`, shared with the news | 25,000 rows by default; 50,000 in production since 2026-12-28 | 100,000 written a day |
| Worker, `ENRICH_MAX_DB_BYTES` (whole database, both versions) | 300 MB | 500 MB a database |
| Air, `daily_request_limit` | 400 | 100,000 requests a day |
| D1 queries in one request (most seen: 16) | | 50 |

The news writes about 2,000 rows a day and about as many for expiry, so both fit under 25,000. During a `radar.v1` first fill
or repair (up to 20,000 rows a day) enrichment can be refused and goes the next day. The news (about 21 MB for 90 days at
2.7 KB an item) and enrichment together stay under 300 MB even in the 3.4 column.

## Limitations

- **Not tried on the real Cloudflare:** CPU time against the free 10 ms (the news Worker is already near it at 10 records; a
  `radar.v2` batch holds 5), real D1 row counts, real data.
- **`extract.v3`** (PR #84) is merged and the tests run against it. It has not run on the Air with real answers.
- **[`extract.v4`](RADAR_EXTRACT_V4.md#5-compatibility-export-and-decision-desk)** changes nothing in this contract. A signal
  about a subtype, input or derivative is not sent; a claim's scope travels as codes in `flags`.
- `stale` compares attempts. An article whose text was recovered but not yet queued again is not marked.
- Themes, macro items and value chains are not exported.
- The projection is rebuilt from the whole window each run. Fine at this size; not measured on the Air.
- A retraction batch counts both tables once a day to set the day's cap.

## Integration

Done in the repository (2026-12-28), with nothing applied or deployed:

| | Where |
|---|---|
| D1 migration 0002 in the migration directory | `cloud/radar-ingest/migrations/` |
| local database step 26, `radar_enrich_deliveries` | `shared/db/migrations.py` |
| combined `radar.v1` + `radar.v2` Worker as `main` | `cloud/radar-ingest/wrangler.jsonc` → `src/enrichment/entry.js` |
| switches, commands, news-first guard, verify and repair | `settings.yaml`, `shared/radar/__main__.py`, `shared/radar/export_v2/sync.py` |

**The local step applies itself:** any command that writes upgrades the database when it starts (after a copy in
`pre-upgrade/`). Updating the Air to this code therefore adds step 26, and every earlier step it does not have yet.

## Preflight

Read-only, 2026-12-28, through the Cloudflare connector (GET requests and `SELECT` statements; nothing was changed).

| Checked | Found |
|---|---|
| D1 `radar-prod` | EEUR, 5.2 MB, only `0001_init.sql` applied; its schema equals the file |
| 0002 against it | adds 7 tables, 4 indexes, 4 triggers and 4 `meta` keys; no name is taken; nothing existing changes |
| Data | 1,940 items, 7,488 entities, 0 days, 2 syncs, **none complete**: the first fill is unfinished |
| Worker `radar-ingest` | the 4 modules equal `main` (`75b9908`); live version `ca8007a2-47f3-4cba-94d9-214b05a1497a` |
| Bindings | `DB` → `radar-prod`; `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`, `ACCESS_CLIENT_ID`, `ALLOWED_HOST`; no optional limit set |
| Exposure | custom domain only; `workers.dev`, preview URLs, routes and cron off; Access app with one service-token policy |
| Automatic deploy | no build trigger on the Worker: a merge deploys nothing |
| Dev | the D1 `radar-dev` and the Worker `radar-ingest-dev` **no longer exist** (404); its Access app and token still do |
| Decision Desk (Pages) | deployed at `7f5488e` with the `radar.read.v2` routes; **no D1 binding and no Access values**, so they answer 503 |

**Quotas** (Workers Free, shared by the whole account, use of the last 8 days):

| Limit a day | Free | Seen | `radar.v2` adds |
|---|---|---|---|
| Worker requests | 100,000 | about 5,000 | a few hundred at most |
| D1 rows written | 100,000 | about 2,000; 25,000 on the first-fill day | 3,000–10,000 (table above) |
| D1 rows read | 5 million | about 2.5 million, almost all from other projects | 20,000–32,000 |
| D1 storage | 5 GB, 500 MB a database | about 20 MB in all | 122–200 MB after 90 days |

The account's plan could not be read through the connector (403); that it is Workers Free rests on the owner's dashboard check
of 2026-12-27. Read it again before the rollout.

## Rollout

Each step is its own approval. **Steps 2, 3 and 4 completed on 2026-12-28.** Step 1 is still in progress. The sender waits for a complete news sync before sending enrichment.

1. **Finish the `radar.v1` first fill** (by hand, [RADAR_SYNC.md](RADAR_SYNC.md#first-fill)). Until a sync is committed as
   complete, the guard sends nothing of `radar.v2`.
2. **D1:** note the Time Travel bookmark, then apply `0002_enrichment.sql` to `radar-prod` and record it in `d1_migrations`
   (`wrangler d1 migrations apply radar-prod --remote --env production`, or by hand through the connector as for 0001). The
   `radar.v1` Worker ignores the new tables.
3. **Worker:** upload the 8 modules of `src/` under their paths (`enrichment/entry.js` as main module, `../index.js` beside the
   folder), with `compatibility_date` `2026-12-01`, the `DB` binding, and `keep_bindings: ["plain_text"]` so that the values set
   on the Worker stay. **Do not use `wrangler deploy`:** it would replace them with the empty ones of `wrangler.jsonc`.
   Check anonymous rejection and both authenticated state endpoints as described in the production record below.
4. **Air:** update the code (database step 26, with its `pre-upgrade/` copy).
5. **Look before sending:** `python -m shared.radar.export_v2 --out FILE`, and count events per article for a few days.
6. **One run by hand:** `radar.sync.enabled` and `radar.enrich_sync.enabled` true, `enrich-sync --target prod`, then
   `--verify`. Read the Worker's CPU time and D1's row counts before going on.
7. **Decision Desk:** bind `radar-prod` as `RADAR_DB` in production with `ACCESS_TEAM_DOMAIN` and `ACCESS_AUD` (its own
   repository and approval), then look at the page with real data.
8. **Automatic, last:** `after_sync: true` in a pull request of its own, and only then the Hermes job of
   [RADAR_SYNC.md](RADAR_SYNC.md#scheduled-sync-package-e).

`radar.v2` shows something only if enrichment runs on the Air (`radar.enrich`, off; [RADAR_ENRICHMENT.md](RADAR_ENRICHMENT.md)).
This branch does not turn it on and makes no AI call.

### Production record, 2026-12-28

Steps 2 and 3, from `main` at `c767087`, through the Cloudflare connector. No subscription or paid service was touched.

| | |
|---|---|
| Recovery point (D1 Time Travel bookmark, 11:34 UTC, before the migration; 7 days on Free) | `0000000b-00000000-0000514f-a158671189b13662e2e3acad1a345819` |
| Worker version before | `ca8007a2-47f3-4cba-94d9-214b05a1497a` |
| Worker version now (deployment `29a969de-9dce-4846-99d5-241ed85b10ab`) | `381383ba-16cd-4435-8cad-856782097aec` |
| Migration | `0002_enrichment.sql`, one batch, 29 rows written, recorded at 11:35:23 UTC |
| `radar.v1` data | 1,940 items, 7,488 entities, 2 syncs, 194 batches: every row of every `radar.v1` table as before (fingerprints) |
| Schema | `radar.v1` objects unchanged; the new ones equal the file; `quick_check` ok, no foreign key error |
| Deployed code | the 8 modules equal `main` (hashes) |
| Settings | the 5 bindings, custom domain, `workers.dev` and previews off, no cron, Access policy: as before |
| From outside | 7 requests without a valid identity (GET and POST, both versions, fake token, forged JWT): all 401 by Access |

**Authenticated checks from the Air (Hermes, 2026-12-28).** Using `sync.transport_for("prod")`, GET `/v1/state`
returned HTTP 200 with schema 1 and GET `/v2/enrichment/state` returned HTTP 200 with schema 2. Both contracts matched.
These checks sent no records and did not verify delivery. With sync disabled, `sync --target prod --verify` exits
before making a request. When enabled, that command compares v1 delivery records only.

## Rollback

| Undo | How | Effect |
|---|---|---|
| sending | `radar.enrich_sync.after_sync: false`, or `enabled: false` | stops at once; `radar.v1` goes on |
| receiving | `UPDATE meta SET value = '1' WHERE key = 'enrich_paused'` on D1 | `radar.v2` writes answer 423; `radar.v1` goes on |
| Worker | deploy the earlier version again (`ca8007a2-…` above: dashboard → Deployments, or `POST …/deployments`) | `radar.v1` only; code, values and binding of that version |
| D1 | **leave the tables**: harmless to `radar.v1`. To remove them, drop `signals`, `event_articles`, `event_entities`, `events`, `analyses`, `enrich_batches`, `enrich_syncs`, delete the `meta` keys `enrich_%` and the `d1_migrations` row of 0002 | only after the Worker is back on `radar.v1` or `radar.v2` is off |
| Air database | nothing to undo: step 26 only adds a table. To run older code, it may stay | older code ignores it |
| code | revert the pull request | the migration file leaves the directory; a database that has it keeps it |

Cloudflare keeps a Worker version for 30 days. D1 Time Travel (7 days on Free) restores the **whole** database, news included;
since the cloud copy can be rebuilt from the Air, it is the last resort.

## Tests

```bash
uv run pytest -q tests/radar/export_v2
```

The end-to-end tests run the real Worker code on Node 22.13 or newer with its SQLite; without Node they are skipped.
`test_command.py` drives the command through both syncs, the guard, verify and repair, and against today's `radar.v1`-only
Worker and a database without 0002. All records are made up.

Checked once by hand on 2026-12-28 in the local emulator (`wrangler` 4.177.0, workerd, local D1; not part of the suite):
`wrangler d1 migrations apply` takes 0001 and 0002; `wrangler deploy --dry-run` bundles the entry (59 KiB); workerd loads the 8
modules under their repository paths; the client's news-first guard, sync, verify and a correction work; `sync_closed`,
`stale`, `removal_refused`, `retraction_limit`, `write_budget` and the pause reach the client as such.
