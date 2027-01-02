# Radar sync — from the Air to the cloud copy (P2.2)

How the Daily Radar leaves the local database. Data shape: [RADAR_CONTRACT.md](RADAR_CONTRACT.md). Architecture and phases:
[DAILY_RADAR_PLAN.md section 8](DAILY_RADAR_PLAN.md#8-p2--private-feed-approved-architecture). Decisions:
[DECISIONS.md](../DECISIONS.md), 2026-12-27.

**State: package A merged. Dev is switched off. Production has its database, Worker, Access application and host name; an
anonymous request is refused by Access and the Air's token reaches it. The first fill completed on 2026-12-28.
The owner reported a verified manual radar.v1 sync and an enabled Hermes schedule on 2026-12-30.
The first scheduled run still needs confirmation.**

## Packages

| | Content | Needs | State |
|---|---|---|---|
| A | sync client, ingest Worker, D1 schema, tests | approval | merged (#77) |
| B | D1 `radar-dev` and `radar-prod`, two Workers | A merged, Cloudflare plan confirmed, approval for each resource | done |
| C | Access application (Service Auth only), then the host name, service token, `.env` | B; I enter the secrets | dev done, then switched off; prod done |
| D | the first fill, on production, with no rehearsal on dev | C, P2.1 deployed on the Air | first batch of ten records sent; first fill run 1 done, the rest by hand |
| E | Hermes job, one week of watching | D | [scheduled](#scheduled-sync-package-e) on 2026-12-30, first scheduled run unconfirmed |

Each package starts only when I say so. Reading the news (API and page) is P2.3 and is not part of any of these.

## What exists

Made on 2026-12-27 by hand through the Cloudflare connector, and read back.

**Production**

| Resource | State |
|---|---|
| D1 `radar-prod` (`574dbf99-484c-4be9-80f6-93fd1a21471f`, region EEUR) | `0001_init.sql` and, since 2026-12-28, `0002_enrichment.sql` ([radar.v2](RADAR_EXPORT_V2.md#production-record-2026-12-28)) applied and recorded in `d1_migrations` |
| Worker `radar-ingest` | since 2026-12-28 the combined `radar.v1` + `radar.v2` entry, the eight modules of `src/`, same hashes as `main`; bound to `radar-prod`; `ACCESS_*` set |
| Service token `radar-prod` | made by me, entered on the Air by me; expires 2027-12-27; never used yet |
| Access application `radar-ingest` | one Service Auth policy admitting only that token; no Allow or Bypass; 401 on failure |
| Host name `radar-ingest.truecost.lol` | custom domain, attached after the three above read back correctly; no route, `workers.dev`, preview URL or cron |

Checked by me on 2026-12-27: an anonymous `GET /v1/state` answered 401 with Access's own page, so it did not reach the
Worker. Later the same day I updated the Air (`665a3d9`, database step 22) and `GET /v1/state` with its token answered: not
initialised, not paused, no row written. `worker_version` reads `unknown` only because the Worker has no `WORKER_VERSION`
variable; which code runs is shown by the module hashes.

**Dev, switched off**

| Resource | State |
|---|---|
| Host name | detached: no custom domain, DNS record, route, `workers.dev`, preview URL or cron |
| Service token `radar-dev` | disabled, never used; its secret is on the Mac and no longer accepted |
| D1 `radar-dev`, Worker `radar-ingest-dev`, Access application | kept, idle; no record in the database |

Read on 2026-12-28: the D1 `radar-dev` and the Worker `radar-ingest-dev` no longer exist; the Access application and the
token do. Using dev again means making both anew.

Idle resources cost no request and no row; they count only against the free limits on how many may exist. To use dev again:
enable the token, then attach the host name (the Access application is still in place). Removing dev for good is a separate
decision.

**To undo production:** detach the host name, disable the token, delete the Access application, the Worker and the database
(it can be rebuilt from the Air), and put the placeholder back in `wrangler.jsonc`.

A host name is never attached before its Access application: without one, every anonymous request would reach the Worker and
spend the account's daily requests.

Because there is no rehearsal, these are first seen on production: the real D1's row counts, CPU time against the free 10 ms,
the triggers, and Access's token fields for a service token.

## First send

One batch of ten records, run once by hand on the Air. The client has no option for that, so the run sets
`daily_request_limit: 1`, `batch_size: 10` and `enabled: true` in its own memory only; `settings.yaml` stays off and nothing is
scheduled. It runs `--init`, one ordinary sync (committed as not complete) and `--verify`. Tried beforehand against the Worker
on Node with made-up records. The full first fill is a separate decision.

**Result (2026-12-27, run by the owner):** 10 records sent, 5412 waiting, the two copies match. Read back in D1: 10 items, 45
entities, 0 days, one sync not completed. The receiver charged 133 rows (3 per batch, 4 per item, 2 per entity). D1's own
`rows written` figure did not show the run yet.

**Worker CPU (Cloudflare analytics):** 11 requests, no error. In the ten requests of the run the highest was 9.7 ms; one
earlier single request, five minutes before the run, took 13.2 ms. The free plan's limit is 10 ms per request, and the fill's
planned batches hold 25 records, not 10. So the fill should keep 10 records per batch, and CPU should be read again after its
first day.

## First fill

Run 1 done 2026-12-27. By hand on the Air, one run per UTC day (the day turns at 03:00 Turkey time), outside the
Eye's passes, about three runs. As in the first send, the run sets `enabled: true` and `batch_size: 10` in its own memory
only; it runs one ordinary sync and `--verify`. It stops on its own if the fill is complete or the day's share is used. A
receiver error (also a CPU limit, which answers 503) ends the run; accepted batches stay recorded and the rest is sent by a
later run. CPU and D1's own count are read after the first run, before the second. Tried beforehand against the Worker on
Node: full send, the receiver's daily cap, a 503 midway.

**Run 1 (owner):** 1,940 delivered in all, 3,482 waiting, verification passed, not complete. Read back: 1,940 items, 7,488
entities, 0 days (they go last), database 5.2 MB. The receiver charged 23,318 rows; D1's own count showed 23,129. Worker: 201
requests since 19:08 UTC, no error, CPU median 6.1 ms, 90th percentile 9.7 ms, 99th 18.3 ms, highest 22.6 ms. Cloudflare
tolerates only infrequent overruns of the 10 ms limit, so **runs 2 and 3 use 5 records per batch** (approved 2026-12-27; about 380
requests and 1,000 more rows a day).

## Flow

```text
Air: SQLite -> radar.v1 view -> changed records -> batches (`radar.batch_size` 5; the receiver takes at most 25)
  -> HTTPS + Access service token -> radar-ingest Worker -> D1
  -> commit: "that was everything", with scan freshness
```

`python -m shared.radar sync --target dev|prod [--quiet | --init | --verify | --repair]`

What the enrichment found (`radar.v2`) travels to the same receiver after this sync, when its own switches are on
([RADAR_EXPORT_V2.md](RADAR_EXPORT_V2.md#switches-and-commands); off).

1. One sync at a time (`radar-sync.lock`); a second one leaves.
2. `GET /v1/state`: same versions, same database (`source_id`), not paused. Otherwise nothing is sent.
3. Only new, changed and expired records are planned. Removals travel in their own batches, after the rest.
4. A batch is recorded in `radar_deliveries` only after the Worker accepted it. The delivery target is `dev:<epoch>` or
   `prod:<epoch>`, so a rebuilt cloud database receives everything again and no record is erased.
5. `POST /v1/commit` with `complete: true` only when nothing was left. The Worker refuses it unless the announced batches and
   records are exactly the distinct batches that arrived. Until then the sync does not count as complete.

A sync is `sync_id` (the `generated_at` of its batches; the client takes a time after the receiver's watermark, so two
syncs never share one). Within it a batch is known by its `batch_id`: sent again, it is
answered as taken and nothing is written or counted. A completed sync accepts nothing more: another batch or a different
commit is refused (`sync_closed`), and the same commit again is answered without a write.

## Scheduled sync (package E)

**Scheduled** (Hermes job `radar-sync`, owner's report, 2026-12-30). One Hermes script-only job, separate from the Eye's, so a failed sync cannot stop a pass:

```text
45 7,13,20 * * *
cd ~/Downloads/investment-agents && /Users/jans./.local/bin/uv run python -m shared.radar sync --target prod --quiet
```

- **Waiting for the Eye.** A `--quiet` run first looks for a running Eye pass (`runs`, job `eye`) and waits for it, at most
  `radar.sync.wait_for_eye_minutes` (45), then sends what there is. A `running` row older than 3 hours is a dead process and is
  not waited for. A run by hand does not wait. The Eye is never touched.
- **A pass that starts late, after the sync,** leaves with the next one. The page shows the last scan and the last sync
  separately, so this is visible.
- **A missed run** needs nothing: the next one sends whatever the cloud lacks.
- **Telegram:** nothing when all is well; an error at once, an unreachable receiver on the third failure in a row; a reached
  daily limit and a token near its end as one line.

**To switch on, in this order:** the first fill is complete → `radar.sync.enabled: true` in a pull request of its own → the Air
is updated → one run by hand and `--verify` → the job is added. **To switch off:** remove the job; `enabled: false` also stops
runs by hand.

## The Worker

| Route | Does |
|---|---|
| `GET /v1/state` | versions, `epoch`, `source_id`, watermark, paused, rows written today, size, last complete sync |
| `POST /v1/init` | binds an empty copy to one database, once |
| `POST /v1/batches` | one `radar.v1` batch, one transaction |
| `POST /v1/commit` | `radar.sync.v1`: closes a sync, once |
| `GET /v1/manifest?kind=items\|days&after=` | ids and hashes, 1,000 at a time |

No route returns news. Writes need the header `X-Radar-Source`; a repair also sends `X-Radar-Repair: 1`.

`radar.sync.v1`:

```json
{"contract": "radar.sync.v1", "sync_id": "2026-12-27T18:00:00Z", "complete": true,
 "window": {"days": 90, "from": "2026-09-29", "to": "2026-12-27"}, "batches": 3, "records": 51,
 "health": {"sources": [{"source": "emtia", "last_scan_at": "2026-12-27T17:00:00Z", "outcome": "complete"}],
            "pending_translations": 0}}
```

| Refusal | Meaning |
|---|---|
| 401 `unauthorized` | no valid token of the one service |
| 404 `not_found` | unknown route or another host name |
| 409 `not_initialised`, `wrong_source` | the copy belongs to no database, or to another one |
| 409 `stale`, `clock`, `window` | older than what arrived before; a clock or window that does not fit |
| 409 `removal_refused` | a removal that age does not explain |
| 409 `incomplete` | a commit that does not add up to the batches that arrived |
| 409 `sync_closed` | something new for a sync that is already completed |
| 413, 422 | too large; not exactly `radar.v1` or `radar.sync.v1` |
| 423 `paused` | switched off |
| 429 `write_budget`, `d1_quota` | a daily limit: the sender waits for the next day |
| 507 `storage_full` | above the size limit: only removals are taken |
| 503 `config` | a setting is missing: everything is refused |

## Limits

| Where | Limit | When reached |
|---|---|---|
| Air | 20,000 expected rows and 500 batches a UTC day | the rest goes the next day |
| Worker | 25,000 rows a day charged by batches: an upper bound of what D1 counts, taken before writing (commits are not charged) | 429 |
| Worker | 350 MB database | new records refused, removals accepted |
| Worker | 256 KB a request, 25 records | refused |
| Worker | `meta.paused` other than `0` | every write refused |

**What must hold when requests overlap** is enforced in the database, inside the one transaction that writes, not by what
the Worker read before it: the write and repair limits are a `CHECK` on `counters`, a batch is one row of `sync_batches`, and
triggers refuse a completed or older sync and a commit that does not add up. So a write is never left uncounted, nor counted
without being made.

The Air settings are in `settings.yaml` (`radar.sync`). The Worker variables are `DAILY_WRITE_LIMIT`, `MAX_DB_BYTES` and
`WINDOW_DAYS` (defaults 25000, 350000000, 90; production sets `DAILY_WRITE_LIMIT` to 50000 since 2026-12-28). `WINDOW_DAYS` and `radar.window_days` must be changed together.

**Capacity, estimate:** about 10 rows a new article. At 87 articles a day this is about 2,000 rows a day, and a full 90-day
first fill (about 80,000) takes about 5 days. These caps are comfortable at three times today's volume and **too small at ten
times** (about 20,000 a day from ordinary work): raise them deliberately then, still under the free 100,000 for the whole account.

**Cloudflare costs $0.** The account is on Workers Free: I read it in the dashboard on 2026-12-27 (the connector may not read
subscriptions). Over a free limit, requests fail and nothing is billed. If the plan is ever changed to paid, the platform no
longer stops an overrun and the limits above are the only guard.

## Security

- No Cloudflare administration token on the Air. Writing needs one Access service token; the Worker checks Access's signed
  token again (team, audience, expiry, and that it is that one service). A missing setting refuses everything.
- `workers_dev` and preview URLs are off; another host name is refused.
- The token is read from `RADAR_ACCESS_CLIENT_ID` and `RADAR_ACCESS_CLIENT_SECRET` in `.env`. It is never printed, logged or
  sent anywhere but the receiver; redirects are not followed, so a sign-in page never gets it.
- The Worker logs no request and no content.
- Never sent: holdings, trades, personal finance, article bodies, AI prompts or answers, cookies, keys, error texts.
- Rotation: make a new token, allow it, change `.env` and `ACCESS_CLIENT_ID`, delete the old one.
  `radar.sync.token_expires` warns from 30 days before the last day.

## When something goes wrong

| Case | What happens |
|---|---|
| Air off, Cloudflare down | the cloud keeps the last data; P2.3 must show it as old. A scheduled run (`--quiet`) reports the third failure in a row |
| A quota or limit | stops until the next day with a message |
| Crash, lost answer, batch twice | what was not recorded is sent again; the same record writes nothing and is counted once |
| Two syncs | the second leaves |
| The Eye still running at the scheduled time | the sync waits (at most 45 minutes), then sends what there is |
| An old batch late | 409 `stale`; a record is never replaced by an older one |
| A restored backup | changed records go again; what only the cloud has stays until `--verify` shows it and `--repair` removes it, at most 1 in 20 a day |
| Wrong or empty database | no `source_id`, or another one: nothing is sent; `--init` refuses a database without news |
| Cloud database rebuilt | new `epoch`: `--init`, then everything is sent again |
| A record the Worker refuses (422) | the sync stops and says so; nothing is skipped |
| Expired or wrong token | 401 at once; no retry |

## Known limits

- The charge is an upper bound, so the daily limit can stop writing somewhat before D1 has counted that many rows.
- A commit's few rows are not charged, and the number of commits a day is not limited (only the token holder can send one).
- Deliveries are counted by batch: two different batches of one sync holding the same record count as two. The client divides
  records among its batches, so it does not send such a pair.
- The pause switch and the size limit are read before the transaction: a request already under way may still be written.

`--verify` compares the hashes stored when each record was written with what was recorded as delivered. It does not read the
cloud rows again, so a row changed by hand in D1 is not seen.

## What package A shows, and what it does not

The tests run the Worker on Node with Node's SQLite standing in for D1 and a key made in the test standing in for Access.

Checked by hand on 2026-12-27 in Cloudflare's local emulator (`wrangler` 4.177.0, workerd, local D1, made-up records; not part
of the test suite): the migration with its triggers applies; `wrangler deploy --dry-run` accepts `wrangler.jsonc`; the
client's first sync and `--verify` match; of five one-record batches sent at once under a limit of 20 rows, one passed; a batch
sent three times at once counted once; a completed sync refused a new batch and a `complete: false` commit; of two repairs at
once, one passed. D1's own row counts never exceeded the charge: 253 of 253 for 25 new items, 653 of 753 and 328 of 603 when
entities were added and removed, 24 of 54 for a repair.

Package D still has to measure or confirm, on production since dev is off:

- the real D1's `rows_written` and size;
- CPU time per request against the free 10 ms (the emulator does not limit it);
- Access's real token fields for a service token (`common_name`), and that anonymous requests never reach the Worker;
- the host names and the deployment itself.

## Tests

`uv run pytest -q tests/radar`. The Worker's own tests (`cloud/radar-ingest/test/`) and the client's end-to-end tests run
inside pytest when Node 22.13 or newer is installed, and are **skipped** without it. They need no package, no account and no
network. The contract cases in `tests/radar/fixtures/contract_cases.json` are read by both sides.

## Rollback

Package A: revert the pull request; no database step was added and the local database is only read, apart from delivery
records and one `settings` row written by `--init` (neither exists until sync is switched on). Package B: see "What exists". Later: switch
`radar.sync.enabled` off and set `meta.paused`; the D1 copy can be deleted and rebuilt at any time.
