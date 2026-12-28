// Everything of radar.v2 that touches D1. A batch is one db.batch() call, so one transaction. The statements are set-based
// (one per table, over json_each), so their number does not grow with the records: a free Worker may run 50 a request.
// Whatever must hold however requests overlap is enforced inside the transaction by the schema.

import { canonical, sha256 } from "../contract.js";
import { addDays, istanbulDay, stamp, Refused } from "../store.js";

export const MANIFEST_PAGE = 1000;
const KEEP_DAYS = 90;
const RETRACTIONS_AT_LEAST = 50;          // a day; more when the copy is large: one record in five
// The most rows D1 should count, index entries included. An index row and its own index: 2.
export const COST = { event: 2, analysis: 1, child: 2, batch: 4 };
const REFUSALS = { sync_closed: 409, stale: 409, incomplete: 409, write_budget: 429, repair_limit: 409 };
const CODE = { repair_limit: "retraction_limit" };

export async function enrichMeta(meta) {
  if (!meta.enrich_schema_version) throw new Refused(503, "schema");          // 0002 is not applied
  return meta;
}

const links = (event) => event.articles.map((l) => [l.article_id, event.id, l.relation]);
const entityRows = (event) =>
  [...new Set(event.entities.map((e) => JSON.stringify([e.type, e.key, event.day, event.id])))].map((row) => JSON.parse(row));
const signalRows = (record, owner) => record.signals.map((s, n) =>
  [s.entity, s.family, record.day, owner, n, s.metric, s.direction, s.status, s.counted ? 1 : 0, s.confidence]);

const column = (path) => `json_extract(value, '$.${path}')`;
const at = (n) => `json_extract(value, '$[${n}]')`;
const from = (columns) => `SELECT ${columns.join(", ")} FROM json_each(?1) WHERE true`;

const EVENT_COLUMNS = ["id", "day", "confidence", "counted", "children", "body", "hash"];
const UPSERT_EVENTS = `INSERT INTO events (${EVENT_COLUMNS.join(", ")}, sync_id)
  ${from([...EVENT_COLUMNS.map(column), "?2"])}
  ON CONFLICT (id) DO UPDATE SET ${[...EVENT_COLUMNS.slice(1), "sync_id"].map((c) => `${c} = excluded.${c}`).join(", ")}`;
const ANALYSIS_COLUMNS = ["article_id", "day", "status", "stale", "analyzed_at", "children", "body", "hash"];
const UPSERT_ANALYSES = `INSERT INTO analyses (${ANALYSIS_COLUMNS.join(", ")}, sync_id)
  ${from([...ANALYSIS_COLUMNS.map(column), "?2"])}
  ON CONFLICT (article_id) DO UPDATE SET
    ${[...ANALYSIS_COLUMNS.slice(1), "sync_id"].map((c) => `${c} = excluded.${c}`).join(", ")}`;
const ADD_LINKS = `INSERT INTO event_articles (article_id, event_id, relation) ${from([0, 1, 2].map(at))}`;
const ADD_ENTITIES = `INSERT INTO event_entities (type, key, day, event_id) ${from([0, 1, 2, 3].map(at))}`;
const ADD_SIGNALS = `INSERT INTO signals (entity, family, day, owner_id, n, metric, direction, status, counted, confidence)
  ${from([0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map(at))}`;

const IN = "IN (SELECT value FROM json_each(?1))";
const RECORD_BATCH = "INSERT INTO enrich_batches (sync_id, batch_id, records) VALUES (?1, ?2, ?3)";
// What the batch costs, plus the index rows it replaces or removes, read before they change.
const CHARGE = `INSERT INTO counters (name, used, cap)
  SELECT ?1, ?2 + ${COST.child} * (coalesce((SELECT sum(children) FROM events WHERE id IN (SELECT value FROM json_each(?3))), 0)
    + coalesce((SELECT sum(children) FROM analyses WHERE article_id IN (SELECT value FROM json_each(?4))), 0)), ?5 WHERE true
  ON CONFLICT (name) DO UPDATE SET used = counters.used + excluded.used, cap = excluded.cap`;
// Corrections take records away for a reason age does not explain: only so many a day. The cap is set by the day's first
// retraction, from what is held before it, so the tables are counted once a day and not on every batch.
const OPEN_RETRACTIONS = `INSERT INTO counters (name, used, cap)
  SELECT ?1, 0, max(${RETRACTIONS_AT_LEAST}, ((SELECT count(*) FROM events) + (SELECT count(*) FROM analyses)) / 5)
  WHERE NOT EXISTS (SELECT 1 FROM counters WHERE name = ?1)`;
const CHARGE_RETRACTIONS = "UPDATE counters SET used = used + ?2 WHERE name = ?1";
const WATERMARK = "UPDATE meta SET value = ?1 WHERE key = 'enrich_watermark' AND value < ?1";

function refusal(error) {
  const code = Object.keys(REFUSALS).find((word) => new RegExp(`\\b${word}\\b`).test(String(error?.message)));
  return code ? new Refused(REFUSALS[code], CODE[code] || code) : error;
}

export async function arrived(db, syncId, batchId) {
  return Boolean(await db.prepare("SELECT 1 AS n FROM enrich_batches WHERE sync_id = ?1 AND batch_id = ?2")
    .bind(syncId, batchId).first());
}

const size = (batch) =>
  batch.events.length + batch.analyses.length + batch.remove.events.length + batch.remove.analyses.length;
export const AGAIN = (batch) => ({ written: 0, unchanged: size(batch), duplicate: true });

async function stored(db, sql, keys) {
  if (!keys.length) return new Map();
  const rows = (await db.prepare(sql).bind(JSON.stringify(keys)).all()).results;
  return new Map(rows.map((row) => [row.id, row]));
}

export async function applyBatch(db, batch, { now, size: bytes, windowDays, writeLimit, enrichWriteLimit, maxDbBytes }) {
  const syncId = batch.generated_at;
  const events = await stored(db, `SELECT id, hash, day FROM events WHERE id ${IN}`,
    [...batch.events.map((e) => e.id), ...batch.remove.events.map((r) => r.id)]);
  const analyses = await stored(db, `SELECT article_id AS id, hash, day FROM analyses WHERE article_id ${IN}`,
    [...batch.analyses.map((a) => a.article_id), ...batch.remove.analyses.map((r) => r.id)]);

  // "expired" is believed only for a record that is old here too
  const limit = addDays(istanbulDay(now), 2 - windowDays);
  const cutoff = batch.window.from < limit ? batch.window.from : limit;
  let retracted = 0;
  const removed = {};
  for (const [kind, held] of [["events", events], ["analyses", analyses]]) {
    removed[kind] = [];
    for (const removal of batch.remove[kind]) {
      const row = held.get(removal.id);
      if (!row) continue;
      if (removal.reason === "expired" && row.day >= cutoff) throw new Refused(409, "removal_refused");
      if (removal.reason === "retracted") retracted += 1;
      removed[kind].push(removal.id);
    }
  }
  if ((batch.events.length || batch.analyses.length) && bytes > maxDbBytes) throw new Refused(507, "storage_full");

  let unchanged = 0;
  const changed = async (records, held, key) => {
    const out = [];
    for (const record of records) {
      const hash = await sha256(canonical(record));
      if (held.get(record[key])?.hash === hash) unchanged += 1;
      else out.push({ record, hash });
    }
    return out;
  };
  const newEvents = await changed(batch.events, events, "id");
  const newAnalyses = await changed(batch.analyses, analyses, "article_id");

  const eventLinks = [], eventEntities = [], signals = [];
  let cost = COST.batch;
  const eventValues = newEvents.map(({ record, hash }) => {
    const own = { links: links(record), entities: entityRows(record), signals: signalRows(record, record.id) };
    eventLinks.push(...own.links);
    eventEntities.push(...own.entities);
    signals.push(...own.signals);
    const children = own.links.length + own.entities.length + own.signals.length;
    cost += COST.event + COST.child * children;
    return { id: record.id, day: record.day, confidence: record.confidence, counted: record.signals.filter((s) => s.counted).length,
      children, body: JSON.stringify(record), hash };
  });
  const analysisValues = newAnalyses.map(({ record, hash }) => {
    const rows = signalRows(record, record.article_id);
    signals.push(...rows);
    cost += COST.analysis + COST.child * rows.length;
    return { article_id: record.article_id, day: record.day, status: record.status, stale: record.stale ? 1 : 0,
      analyzed_at: record.analyzed_at, children: rows.length, body: JSON.stringify(record), hash };
  });
  cost += COST.event * removed.events.length + COST.analysis * removed.analyses.length;

  const goneEvents = JSON.stringify([...eventValues.map((e) => e.id), ...removed.events]);
  const goneAnalyses = JSON.stringify([...analysisValues.map((a) => a.article_id), ...removed.analyses]);
  const goneOwners = JSON.stringify([...JSON.parse(goneEvents), ...JSON.parse(goneAnalyses)]);
  const today = now.toISOString().slice(0, 10);          // D1 counts its day in UTC
  const run = (sql, ...values) => db.prepare(sql).bind(...values);
  const rows = (sql, values, ...rest) => (values.length ? [run(sql, JSON.stringify(values), ...rest)] : []);

  const statements = [
    // the guards first, so the cost of what is about to be replaced is read before it changes
    run(RECORD_BATCH, syncId, batch.batch_id, size(batch)),
    run(CHARGE, `write:${today}`, cost, goneEvents, goneAnalyses, writeLimit),
    run(CHARGE, `write:enrich:${today}`, cost, goneEvents, goneAnalyses, enrichWriteLimit),
    ...(retracted ? [run(OPEN_RETRACTIONS, `repair:enrich:${today}`),
      run(CHARGE_RETRACTIONS, `repair:enrich:${today}`, retracted)] : []),
    ...(goneOwners === "[]" ? [] : [run(`DELETE FROM signals WHERE owner_id ${IN}`, goneOwners)]),
    ...(goneEvents === "[]" ? [] : [
      run(`DELETE FROM event_articles WHERE event_id ${IN}`, goneEvents),
      run(`DELETE FROM event_entities WHERE event_id ${IN}`, goneEvents)]),
    ...rows(UPSERT_EVENTS, eventValues, syncId),
    ...rows(UPSERT_ANALYSES, analysisValues, syncId),
    ...rows(ADD_LINKS, eventLinks),
    ...rows(ADD_ENTITIES, eventEntities),
    ...rows(ADD_SIGNALS, signals),
    ...rows(`DELETE FROM events WHERE id ${IN}`, removed.events),
    ...rows(`DELETE FROM analyses WHERE article_id ${IN}`, removed.analyses),
    run(WATERMARK, syncId),
  ];
  try {
    await db.batch(statements);
  } catch (error) {
    if (await arrived(db, syncId, batch.batch_id)) return AGAIN(batch);          // its twin got there first
    throw refusal(error);
  }
  return { written: eventValues.length + analysisValues.length + removed.events.length + removed.analyses.length, unchanged };
}

export async function lastComplete(db) {
  const row = await db.prepare(
    "SELECT sync_id, completed_at FROM enrich_syncs WHERE completed_at IS NOT NULL ORDER BY sync_id DESC LIMIT 1").first();
  return row || null;
}

// True when this commit is the one that already completed the sync, false when the sync is not completed.
export async function alreadyCompleted(db, commit) {
  const row = await db.prepare("SELECT batches, records, window_from, window_to, health FROM enrich_syncs "
    + "WHERE sync_id = ?1 AND completed_at IS NOT NULL").bind(commit.sync_id).first();
  if (!row) return false;
  if (commit.complete && row.batches === commit.batches && row.records === commit.records
    && row.window_from === commit.window.from && row.window_to === commit.window.to
    && row.health === JSON.stringify(commit.health)) return true;
  throw new Refused(409, "sync_closed");
}

export async function commitSync(db, commit, { now }) {
  const moment = stamp(now);
  const today = now.toISOString().slice(0, 10);
  const old = stamp(new Date(now.getTime() - KEEP_DAYS * 86400000));
  try {
    await db.batch([
      db.prepare(`INSERT INTO enrich_syncs (sync_id, started_at, completed_at, batches, records, window_from, window_to, health)
          VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)
          ON CONFLICT (sync_id) DO UPDATE SET completed_at = excluded.completed_at, batches = excluded.batches,
            records = excluded.records, window_from = excluded.window_from, window_to = excluded.window_to,
            health = excluded.health`)
        .bind(commit.sync_id, moment, commit.complete ? moment : null, commit.batches, commit.records, commit.window.from,
          commit.window.to, JSON.stringify(commit.health)),
      db.prepare(WATERMARK).bind(commit.sync_id),
      db.prepare("DELETE FROM enrich_syncs WHERE started_at < ?1").bind(old),
      db.prepare("DELETE FROM enrich_batches WHERE sync_id < ?1").bind(old),
      db.prepare("DELETE FROM counters WHERE name GLOB 'write:enrich:*' AND name < ?1").bind(`write:enrich:${today}`),
      db.prepare("DELETE FROM counters WHERE name GLOB 'repair:enrich:*' AND name < ?1").bind(`repair:enrich:${today}`),
    ]);
  } catch (error) {
    if (await alreadyCompleted(db, commit)) return;          // its twin got there first
    throw refusal(error);
  }
}

// Ids, hashes, days and index row counts only, for comparing the two copies.
export async function manifest(db, kind, after) {
  const sql = kind === "events"
    ? "SELECT id AS key, hash, day, children FROM events WHERE id > ?1 ORDER BY id LIMIT ?2"
    : "SELECT article_id AS key, hash, day, children FROM analyses WHERE article_id > ?1 ORDER BY article_id LIMIT ?2";
  const rows = (await db.prepare(sql).bind(after, MANIFEST_PAGE).all()).results;
  return { rows: rows.map((r) => [r.key, r.hash, r.day, r.children]), next: rows.length === MANIFEST_PAGE ? rows.at(-1).key : null };
}
