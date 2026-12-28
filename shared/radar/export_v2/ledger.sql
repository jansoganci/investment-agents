-- PROPOSED database step for shared/db/migrations.py, the next free number after the merged ones (docs/RADAR_EXPORT_V2.md,
-- "Integration"). Only a new table: nothing existing changes and nothing is backfilled. Until then only tests apply it.

-- What a receiver has acknowledged of radar.v2, like radar_deliveries does for radar.v1. The newest row of (target, kind, key)
-- is what it holds. `children` = the cloud index rows of the record, so that the cost of replacing it is known here.
CREATE TABLE radar_enrich_deliveries (
    id           INTEGER PRIMARY KEY,
    target       TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('event', 'analysis')),
    key          TEXT NOT NULL,
    op           TEXT NOT NULL CHECK (op IN ('upsert', 'remove')),
    hash         TEXT,                         -- of the record as delivered; NULL for a removal
    window_day   TEXT,
    children     INTEGER NOT NULL,
    writes       INTEGER NOT NULL,             -- D1 rows this delivery is expected to have cost
    batch_id     TEXT NOT NULL,
    delivered_at TEXT NOT NULL,
    CHECK ((op = 'upsert') = (hash IS NOT NULL))
);
CREATE INDEX radar_enrich_deliveries_key ON radar_enrich_deliveries (target, kind, key, id);
CREATE INDEX radar_enrich_deliveries_time ON radar_enrich_deliveries (delivered_at);

CREATE TRIGGER radar_enrich_deliveries_no_delete BEFORE DELETE ON radar_enrich_deliveries
BEGIN SELECT RAISE(ABORT, 'radar_enrich_deliveries is append-only: rows are never deleted'); END;
CREATE TRIGGER radar_enrich_deliveries_no_update BEFORE UPDATE ON radar_enrich_deliveries
BEGIN SELECT RAISE(ABORT, 'radar_enrich_deliveries is append-only: rows are never changed'); END;
