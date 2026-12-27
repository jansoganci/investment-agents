-- The cloud copy of the Daily Radar (docs/RADAR_SYNC.md). Disposable: the Air can rebuild it. Changes are added as new files.
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
INSERT INTO meta (key, value) VALUES ('schema_version', '1'), ('epoch', lower(hex(randomblob(8)))), ('watermark', ''), ('paused', '0');

CREATE TABLE items (
    id             TEXT PRIMARY KEY,
    sort_at        TEXT NOT NULL,          -- published_at, else first_seen_at
    window_day     TEXT NOT NULL,          -- the Istanbul day that decides when the record may be removed
    source         TEXT NOT NULL,
    url            TEXT NOT NULL,
    title          TEXT,
    published_at   TEXT,
    first_seen_at  TEXT NOT NULL,
    day            TEXT,
    text_status    TEXT NOT NULL CHECK (text_status IN ('full', 'cut')),
    summary_status TEXT NOT NULL CHECK (summary_status IN ('ready', 'pending', 'failed', 'none')),
    summary_en     TEXT,
    summary_tr     TEXT,
    tags           TEXT NOT NULL,          -- JSON
    entities       TEXT NOT NULL,          -- JSON
    hash           TEXT NOT NULL,          -- SHA-256 of the record's canonical JSON
    sync_id        TEXT NOT NULL           -- generated_at of the sync that wrote it last
);
CREATE INDEX items_feed ON items (sort_at, id);
CREATE INDEX items_day ON items (day, sort_at, id);

CREATE TABLE item_entities (
    type    TEXT NOT NULL,
    key     TEXT NOT NULL,
    us      INTEGER NOT NULL,              -- 1 US listed, 0 not, -1 unknown or not a company
    sort_at TEXT NOT NULL,
    item_id TEXT NOT NULL,
    PRIMARY KEY (type, key, us, sort_at, item_id)
) WITHOUT ROWID;
CREATE INDEX item_entities_item ON item_entities (item_id);

CREATE TABLE days (
    day     TEXT PRIMARY KEY,
    items   INTEGER NOT NULL,
    body    TEXT NOT NULL,                 -- the radar.v1 day record
    hash    TEXT NOT NULL,
    sync_id TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE syncs (                       -- one row per commit
    sync_id      TEXT PRIMARY KEY,
    started_at   TEXT NOT NULL,
    completed_at TEXT,                     -- NULL until the sender confirmed that nothing was left
    batches      INTEGER NOT NULL,         -- as the sender announced them
    records      INTEGER NOT NULL,
    window_from  TEXT NOT NULL,
    window_to    TEXT NOT NULL,
    health       TEXT                      -- JSON: last scan per source, waiting translations
) WITHOUT ROWID;

-- The batches that arrived, once each: a batch sent twice is one row, so a commit is compared with distinct deliveries.
CREATE TABLE sync_batches (
    sync_id  TEXT NOT NULL,
    batch_id TEXT NOT NULL,                -- derived from the batch's content
    records  INTEGER NOT NULL,
    PRIMARY KEY (sync_id, batch_id)
) WITHOUT ROWID;

-- Daily limits. A request charges its share in the same transaction as its writes; over the cap, the whole transaction fails.
CREATE TABLE counters (
    name TEXT PRIMARY KEY,                 -- write:YYYY-MM-DD or repair:YYYY-MM-DD (UTC)
    used INTEGER NOT NULL,
    cap  INTEGER NOT NULL,
    CONSTRAINT write_budget CHECK (name NOT LIKE 'write:%' OR used <= cap),
    CONSTRAINT repair_limit CHECK (name NOT LIKE 'repair:%' OR used <= cap)
) WITHOUT ROWID;

-- The rules that must hold however requests overlap. The Worker reads the raised word.
CREATE TRIGGER sync_batches_closed BEFORE INSERT ON sync_batches
WHEN EXISTS (SELECT 1 FROM syncs WHERE sync_id = NEW.sync_id AND completed_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'sync_closed'); END;

CREATE TRIGGER sync_batches_stale BEFORE INSERT ON sync_batches
WHEN NEW.sync_id < (SELECT value FROM meta WHERE key = 'watermark')
BEGIN SELECT RAISE(ABORT, 'stale'); END;

CREATE TRIGGER syncs_immutable BEFORE UPDATE ON syncs
WHEN OLD.completed_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'sync_closed'); END;

CREATE TRIGGER syncs_add_up BEFORE INSERT ON syncs
WHEN NEW.completed_at IS NOT NULL
  AND ((SELECT count(*) FROM sync_batches WHERE sync_id = NEW.sync_id) != NEW.batches
    OR (SELECT coalesce(sum(records), 0) FROM sync_batches WHERE sync_id = NEW.sync_id) != NEW.records)
BEGIN SELECT RAISE(ABORT, 'incomplete'); END;
