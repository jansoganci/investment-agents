-- D1 tables of radar.v2 (docs/RADAR_EXPORT_V2.md). Only new tables and new `meta` keys: nothing of radar.v1 changes, and the
-- radar.v1 Worker runs as before with these tables there. Disposable like the rest of the cloud copy: the Air can rebuild it.
-- A file here says what the database should hold, not what it holds: applying it is its own, approved step (Integration).

INSERT INTO meta (key, value) VALUES ('enrich_schema_version', '2'), ('enrich_epoch', lower(hex(randomblob(8)))),
    ('enrich_watermark', ''), ('enrich_paused', '0');

-- One row per unique development. `body` is the radar.v2 event record; the columns beside it are what is filtered on.
CREATE TABLE events (
    id         TEXT PRIMARY KEY,
    day        TEXT NOT NULL,              -- the newest article day in it
    confidence TEXT NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
    counted    INTEGER NOT NULL,           -- its counted signals
    children   INTEGER NOT NULL,           -- its rows in the three index tables below
    body       TEXT NOT NULL,              -- JSON
    hash       TEXT NOT NULL,
    sync_id    TEXT NOT NULL
) WITHOUT ROWID;
CREATE INDEX events_day ON events (day, id);

CREATE TABLE event_articles (              -- article (= items.id) → events
    article_id TEXT NOT NULL,
    event_id   TEXT NOT NULL,
    relation   TEXT NOT NULL CHECK (relation IN ('first', 'development', 'same_report', 'related')),
    PRIMARY KEY (article_id, event_id)
) WITHOUT ROWID;
CREATE INDEX event_articles_event ON event_articles (event_id);

CREATE TABLE event_entities (              -- entity → events, newest first
    type     TEXT NOT NULL,
    key      TEXT NOT NULL,
    day      TEXT NOT NULL,
    event_id TEXT NOT NULL,
    PRIMARY KEY (type, key, day, event_id)
) WITHOUT ROWID;
CREATE INDEX event_entities_event ON event_entities (event_id);

-- One row per article that was taken up: processing status, freshness, and what belongs to no event.
CREATE TABLE analyses (
    article_id  TEXT PRIMARY KEY,          -- = items.id
    day         TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('analyzed', 'waiting_link', 'failed', 'no_text', 'pending')),
    stale       INTEGER NOT NULL CHECK (stale IN (0, 1)),
    analyzed_at TEXT,
    children    INTEGER NOT NULL,          -- its rows in `signals`
    body        TEXT NOT NULL,             -- JSON
    hash        TEXT NOT NULL,
    sync_id     TEXT NOT NULL
) WITHOUT ROWID;

-- Every signal of every record, for a board per entity. `family` is the column: columns are never added together.
CREATE TABLE signals (
    entity     TEXT NOT NULL,
    family     TEXT NOT NULL CHECK (family IN ('observed', 'supply_pressure', 'demand_pressure', 'inventory_pressure',
                                               'reported', 'forecast', 'hypothesis', 'unconfirmed')),
    day        TEXT NOT NULL,
    owner_id   TEXT NOT NULL,              -- an event id or an article id
    n          INTEGER NOT NULL,           -- its place in the record's `signals`
    metric     TEXT NOT NULL,
    direction  TEXT NOT NULL CHECK (direction IN ('positive', 'negative', 'neutral', 'mixed', 'unknown')),
    status     TEXT NOT NULL,
    counted    INTEGER NOT NULL CHECK (counted IN (0, 1)),
    confidence TEXT NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
    PRIMARY KEY (entity, family, day, owner_id, n),
    CHECK (counted = (family IN ('observed', 'supply_pressure', 'demand_pressure', 'inventory_pressure', 'reported')))
) WITHOUT ROWID;
CREATE INDEX signals_owner ON signals (owner_id);

CREATE TABLE enrich_syncs (                -- one row per commit
    sync_id      TEXT PRIMARY KEY,
    started_at   TEXT NOT NULL,
    completed_at TEXT,                     -- NULL until the sender confirmed that nothing was left
    batches      INTEGER NOT NULL,
    records      INTEGER NOT NULL,
    window_from  TEXT NOT NULL,
    window_to    TEXT NOT NULL,
    health       TEXT                      -- JSON: analysis freshness and processing status
) WITHOUT ROWID;

CREATE TABLE enrich_batches (
    sync_id  TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    records  INTEGER NOT NULL,
    PRIMARY KEY (sync_id, batch_id)
) WITHOUT ROWID;

-- The same rules as radar.v1's, held inside the transaction. The daily limits use `counters` of 0001: rows of enrichment are
-- charged to the shared 'write:<day>' as well as to their own 'write:enrich:<day>'.
CREATE TRIGGER enrich_batches_closed BEFORE INSERT ON enrich_batches
WHEN EXISTS (SELECT 1 FROM enrich_syncs WHERE sync_id = NEW.sync_id AND completed_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'sync_closed'); END;

CREATE TRIGGER enrich_batches_stale BEFORE INSERT ON enrich_batches
WHEN NEW.sync_id < (SELECT value FROM meta WHERE key = 'enrich_watermark')
BEGIN SELECT RAISE(ABORT, 'stale'); END;

CREATE TRIGGER enrich_syncs_immutable BEFORE UPDATE ON enrich_syncs
WHEN OLD.completed_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'sync_closed'); END;

CREATE TRIGGER enrich_syncs_add_up BEFORE INSERT ON enrich_syncs
WHEN NEW.completed_at IS NOT NULL
  AND ((SELECT count(*) FROM enrich_batches WHERE sync_id = NEW.sync_id) != NEW.batches
    OR (SELECT coalesce(sum(records), 0) FROM enrich_batches WHERE sync_id = NEW.sync_id) != NEW.records)
BEGIN SELECT RAISE(ABORT, 'incomplete'); END;
