# Local source archive

Status: implemented on a review branch; not merged or deployed. No production migration has been run.

## Scope

Schema 19 adds `source_records` (one observation/fetch event) and `source_uses` (explicit consumption by a run, with its role). A successful fetch is not automatically a use. Existing financials, prices, corrections, effective view, analysis history, formulas, AI prompts and schema 6 company export are unchanged.

Normal `runlog.run` jobs activate recording using the job's idle metadata connection. SEC and Yahoo clients retain their current requests, validation and return values. No request is made just to populate the archive. Low-level library calls outside a logged job do not silently create a database; programmatic callers can explicitly use `source_archive.session(conn, run_id)` with an idle metadata connection.

## What is captured

- SEC: the actual decoded HTTP response body for CompanyFacts, submissions, lookup and filing content (including 10-K, 10-Q and 20-F when the application fetches them). The original gzip transport encoding is not called a separate source object. Financial facts and both outstanding-share and diluted weighted-share information remain in those source bodies; normalized financial rows keep their existing period/tag/filing fields.
- Yahoo: the received yfinance historical DataFrame (all received columns, index and timezone) plus the application's existing chart representation. This is **parsed library data, not raw Yahoo HTTP**. It includes prices, adjusted closes, dividends, split events and FX history when those are requested normally.
- Quotes: only the `fast_info` fields the application already reads (`market_cap`, `last_price`, `currency`). Enumerating the entire lazy object could cause extra requests, so it is deliberately not done. A provider quote date is not invented.
- TCMB USD/TRY (`shared/prices/tcmb_fx.py`): the decoded EVDS answer for `TP.DK.USD.S` (source `tcmb_evds`, kind `fx_series`, ticker `USDTRY.TCMB`, no company identity). The request metadata holds the series and range, never the key. A run that stores rows from it links it with role `price_rows`; an answer that stores nothing stays observed only, and a failed request is an error event.
- Analysis: the exact effective price/FX/rate rows and applied corrections available to the calculation are archived as **database reuse**, not a fresh provider fetch. The existing Market values, valuation date, FX date and existing outstanding-share selection/date are recorded separately from weighted diluted shares.
- Injected/saved SEC inputs are marked `provided`, never newly fetched. HTTP/network errors and SEC JSON decoding errors retain safe error type/code metadata. They never store exception messages or authentication headers.

## Dates and identity

`fetched_at` is UTC and is populated only for fetched observations. `created_at` is the metadata insert time. `source_date`, `period_end` and `trading_date` are separate nullable fields; a response containing many periods has no fabricated single period. Its periods remain in its payload and normalized financial rows. Database/derived/archive reuse has no new fetched timestamp. `source_uses.used_at` records later use.

Records carry run ID, company/ticker/CIK when known, Git HEAD and a dirty-checkout flag. A source for a different instrument (for example an FX pair) cannot inherit the analysed company's CIK/stock ID. New companies may not have a stock row yet when data arrives; ticker/CIK and run still identify their inputs.

## Files and failure behaviour

Objects are private local files at `DATA_DIR/source_archive/<first-two-hash-characters>/<sha256>.gz`. The digest is over the original decoded bytes, or canonical UTF-8 JSON for application/library inputs. Deterministic gzip, an fsynced temporary file and atomic no-clobber installation prevent partial success. Existing objects are verified, never overwritten. Identical data creates a new observation but no second physical object; consumption is linked separately.

`source_archive.read(id)` verifies gzip, SHA-256, byte length and path containment before decoding. Reading/inspecting an object creates neither a fetch nor a use. Request metadata drops URL credentials/query/fragment and redacts secret-like keys. Response objects are private and are not a place to store credentials.

## Observed is not consumed

`record()` appends only an observation. `capture()` collects newly observed successful IDs without declaring their use. Only an explicit `use(record_id, role=...)` at a consumption boundary appends to `source_uses`, and it requires an active run. Unknown/error records cannot be used. Replay calls `use(..., origin='archive')` after verified inputs enter the calculation; inspection and backup never create use rows.

Analysis links statement and database/Market snapshots when the existing calculation consumes them. Weekly checks that fetch data but skip analysis leave observations without analysis-use links. If weekly analysis reuses an already fetched CompanyFacts body, it links that original record instead of inventing another fetch or injected copy. A successful Yahoo quote rejected before the valuation cross-check remains observed-only; a quote inspected by that cross-check has role `quote_cross_check`. Filing bodies handed to the existing AI processing have roles `ai_filing_input` or `ai_annual_evidence` (not a claim that every byte entered a model prompt). Raw Yahoo chart observations remain available through their fetching run; the calculation's actual input is identified by its effective-price database snapshot, not by declaring every downloaded price a KPI input.

These are record/dataset-level boundaries, not per-field read tracing. Uses describe consumed inputs, not successful completion of the whole job; inspect the linked run's status separately. This branch has not been deployed: no production history is rewritten and no old automatic-use rows are relabelled as verified.

Archive failures raise `ArchiveError`; an error event is attempted when metadata storage is still available. No successful row points to a partial object. A crash or metadata failure after installation can leave a complete unreferenced object. There is no garbage collector or automatic deletion policy in this change.

The metadata connection must be idle: the archive refuses to commit another component's transaction. Normal provider requests occur before the analysis write lock and the run logger owns its separate metadata connection.

## Offline reuse

`tests/test_source_archive_integration.py` reconstructs a company's Facts and Market from verified archived inputs and reruns the existing comparison/grade computation with no network or AI. The comparison matches the saved card. This proves the existing calculation path can reuse these inputs; it is not a generic replay CLI, a historical point-in-time valuation engine, or an AI-thesis replay system. Outstanding legacy inputs cannot be reconstructed retroactively. No old fetch timestamps are backfilled.

## Privacy and Git

Objects and SQLite databases stay local, outside the development checkout. `.gitignore` excludes `source_archive/`, `/data/`, databases and existing secret paths. Export allowlists remain unchanged; tests assert archive tables cannot be read by the exporter and inserting archive/private canaries does not change the company document. Do not add source objects, production database copies, reports containing private records or real local samples to Git.

## Tests

- `python -m pytest -q tests/test_source_archive.py tests/test_source_archive_integration.py tests/test_db.py`
- Run the existing full suite as well. On an environment where opening ports is prohibited, report local HTTP-server tests as blocked, never as passing; do not loosen that restriction to make the total green.
- All tests use temporary databases and existing tracked/synthetic fixtures. No paid AI is needed.

Known limits: direct SEC timeouts/response-read/gzip failures keep their existing propagation but do not all create an archive error event. The offline calculation test does not cover user financial overrides. These paths are not claimed verified; the branch is for review, not unconditional production acceptance.

## Backup and restore: current strategy

The existing nightly `shared.backup` job remains unchanged: SQLite's consistent snapshot goes to the already configured `Investing/Backup/` with the existing seven-daily/four-weekly retention. It does **not** copy raw source objects. With schema 19, that DB-only copy preserves metadata but is not a self-contained raw archive. Do not restore it assuming it contains the payloads.

`shared.source_backup` adds a **manual, offline-local matched bundle**, not another scheduled job or cloud target. It snapshots the database read-only first, inventories only that snapshot's successful references, copies/verifies each unique compressed object once, and includes a manifest with database checksum/size and object inventory. Unreferenced orphan files are not included. Later append-only fetches do not alter that snapshot. The bundle preserves the complete DB, event/use identities and referenced payloads together; it does not include Drive cards, which remain part of the owner's existing card backup process.

Choose an offline local parent directory that already exists, outside DATA_DIR, Drive and all code checkouts. Each destination below must be **new**:

```bash
# DATA_DIR must first be confirmed as the intended LOCAL source data directory.
uv run python -m shared.source_backup backup --destination /offline-local-parent/new-source-bundle

# Restore to a NEW LOCAL DATA_DIR, never over the running database.
uv run python -m shared.source_backup restore --source /offline-local-parent/new-source-bundle --destination /offline-local-parent/new-restored-data
```

Before switching to restored data, keep writers stopped under owner control, confirm the database filename/settings, run integrity/FK checks and verify an archive round trip and event/use rows. Point DATA_DIR at the new local directory only after owner approval. Never combine the restored objects with an unrelated newer nightly DB: its extra references may be missing. Keep the original data and last known-good bundle until acceptance.

Creation/restore refuse existing or overlapping destinations, unsafe relative paths, symlinks, configured Drive and recognizable Dropbox/OneDrive/iCloud locations. Objects and DB are verified before atomic no-clobber publication. A failed attempt cleans its private staging directory and publishes no complete result. Inspection, backup and restore do not declare source use, migrate the original database or start requests.

Custom sync folders cannot be reliably detected by name: the owner must choose a genuinely offline local path. Nothing here uploads, syncs, adds a cloud destination, changes the nightly job or deletes old bundles. Keep a known-good matched bundle after important source/analysis changes; retention is manual. A bundle on the same physical disk protects against accidental deletion, **not disk failure**. An offline external disk or cloud copy requires the owner's explicit destination choice/approval; it is not performed by this change. Bundle recovery point is its own snapshot time, not the latest nightly DB timestamp.

## Deployment (owner action after review/merge approval)

1. Keep the current code revision and make a consistent production SQLite backup plus card backup. Preserve the old production data; do not run this branch against production during review.
2. After the owner explicitly approves merge, deploy the reviewed revision normally on the Air. No merge, main push or production pull is part of this branch task.
3. Before any application command that can auto-upgrade, confirm the resolved DATA_DIR/DB/DRIVE_DIR. With production writes quiescent under the owner's control, run `uv run python -m shared.db upgrade` once. The existing connector also auto-upgrades on write connections, so backing up first is essential.
4. Verify schema 19, old table row counts/content, integrity and foreign keys. A normal subsequent logged fetch/analysis will populate the archive; no bulk refresh is required.
5. Verify an archive round trip and job/source links. Export/publish only if separately approved; no archive field belongs in Decision Desk.

## Rollback

Do not down-migrate or delete archive/history rows. Preserve the objects. If no post-upgrade production work exists, restore the pre-upgrade backup with the prior code revision under owner approval. If new work has occurred, restoring the old backup would discard that work: retain a fresh backup and agree a data-preserving rollback first. Older code's strict read-only version checks may refuse schema 19, so code rollback alone is not promised safe.

## Storage

Storage is compressed **unique** payload bytes plus one small metadata/use row per observation. Unchanged repeated content adds metadata only. Provider revisions and changed rolling price windows create new objects. Measure representative local inputs before choosing a retention policy; no live download, retention automation or whole-SEC bulk cache is introduced here.
