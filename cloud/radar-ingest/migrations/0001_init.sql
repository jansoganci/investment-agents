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

CREATE TABLE syncs (
    sync_id      TEXT PRIMARY KEY,
    started_at   TEXT NOT NULL,
    completed_at TEXT,                     -- NULL until the sender confirmed that nothing was left
    batches      INTEGER NOT NULL,
    records      INTEGER NOT NULL,
    window_from  TEXT NOT NULL,
    window_to    TEXT NOT NULL,
    health       TEXT                      -- JSON: last scan per source, waiting translations
) WITHOUT ROWID;
