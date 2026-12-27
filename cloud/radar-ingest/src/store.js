// Everything that touches D1. Each batch is one db.batch() call, which D1 runs as one transaction, one at a time. Whatever
// must hold however requests overlap (the daily limits, a batch counted once, a completed sync) is enforced inside that
// transaction by the schema (migrations/0001_init.sql), not by what was read before it.

import { canonical, sha256, UNKNOWN_DAY } from "./contract.js";

export const MANIFEST_PAGE = 1000;
const KEEP_DAYS = 90;
// The most rows D1 should count for a change, index entries included. Charged against the daily limit before writing.
// An item that replaces or removes a stored one also pays 2 rows for each stored entity (added inside the transaction).
const COST = { item: (entities) => 4 + 2 * entities, itemRemoved: 4, day: 2, batch: 3, repair: 1 };
const REFUSALS = { sync_closed: 409, stale: 409, incomplete: 409, write_budget: 429, repair_limit: 409 };
const CODE = { repair_limit: "removal_refused" };

export class Refused extends Error {
  constructor(status, code) {
    super(code);
    this.status = status;
    this.code = code;
  }
}

const istanbul = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Istanbul", year: "numeric", month: "2-digit", day: "2-digit" });
export const istanbulDay = (moment) => istanbul.format(moment);
export const addDays = (day, n) => new Date(Date.parse(`${day}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);
export const stamp = (moment) => `${moment.toISOString().slice(0, 19)}Z`;

export async function readState(db) {
  const result = await db.prepare("SELECT key, value FROM meta").all();
  const meta = Object.fromEntries(result.results.map((row) => [row.key, row.value]));
  return { meta, size: result.meta.size_after };
}

export async function lastComplete(db) {
  const row = await db.prepare(
    "SELECT sync_id, completed_at FROM syncs WHERE completed_at IS NOT NULL ORDER BY sync_id DESC LIMIT 1").first();
  return row || null;
}

export async function claimSource(db, sourceId) {
  await db.prepare("INSERT INTO meta (key, value) VALUES ('source_id', ?1) ON CONFLICT (key) DO NOTHING").bind(sourceId).run();
  const row = await db.prepare("SELECT value FROM meta WHERE key = 'source_id'").first();
  if (row.value !== sourceId) throw new Refused(409, "wrong_source");
}

// The sender's clock and window must make sense here, or a wrong clock could remove everything or block every later sync.
export function checkTimes(generatedAt, window, now, windowDays) {
  const today = istanbulDay(now);
  if (Date.parse(generatedAt) > now.getTime() + 10 * 60 * 1000) throw new Refused(409, "clock");
  if (window.to < addDays(today, -2) || window.to > addDays(today, 2)) throw new Refused(409, "clock");
  if (window.from !== addDays(window.to, 1 - window.days) || window.days < windowDays) throw new Refused(409, "window");
}

const UPSERT_ITEM = `INSERT INTO items (id, sort_at, window_day, source, url, title, published_at, first_seen_at, day,
    text_status, summary_status, summary_en, summary_tr, tags, entities, hash, sync_id)
  VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17)
  ON CONFLICT (id) DO UPDATE SET sort_at = excluded.sort_at, window_day = excluded.window_day, source = excluded.source,
    url = excluded.url, title = excluded.title, published_at = excluded.published_at, first_seen_at = excluded.first_seen_at,
    day = excluded.day, text_status = excluded.text_status, summary_status = excluded.summary_status,
    summary_en = excluded.summary_en, summary_tr = excluded.summary_tr, tags = excluded.tags, entities = excluded.entities,
    hash = excluded.hash, sync_id = excluded.sync_id
  WHERE excluded.sync_id >= items.sync_id`;
const CLEAR_ENTITIES = `DELETE FROM item_entities WHERE item_id = ?1
  AND EXISTS (SELECT 1 FROM items WHERE id = ?1 AND sync_id = ?2)`;
const ADD_ENTITIES = `INSERT OR IGNORE INTO item_entities (type, key, us, sort_at, item_id)
  SELECT json_extract(value, '$.type'), json_extract(value, '$.key'),
    CASE json_type(value, '$.us_listed') WHEN 'true' THEN 1 WHEN 'false' THEN 0 ELSE -1 END, ?3, ?1
  FROM json_each(?4) WHERE EXISTS (SELECT 1 FROM items WHERE id = ?1 AND sync_id = ?2)`;
const UPSERT_DAY = `INSERT INTO days (day, items, body, hash, sync_id) VALUES (?1, ?2, ?3, ?4, ?5)
  ON CONFLICT (day) DO UPDATE SET items = excluded.items, body = excluded.body, hash = excluded.hash, sync_id = excluded.sync_id
  WHERE excluded.sync_id >= days.sync_id`;
const DROP_ENTITIES = `DELETE FROM item_entities WHERE item_id = ?1
  AND EXISTS (SELECT 1 FROM items WHERE id = ?1 AND sync_id <= ?2)`;
const WATERMARK = `INSERT INTO meta (key, value) VALUES ('watermark', ?1)
  ON CONFLICT (key) DO UPDATE SET value = excluded.value WHERE excluded.value > meta.value`;
const RECORD_BATCH = "INSERT INTO sync_batches (sync_id, batch_id, records) VALUES (?1, ?2, ?3)";
const CHARGE_WRITES = `INSERT INTO counters (name, used, cap)
  SELECT ?1, ?2 + 2 * coalesce((SELECT sum(json_array_length(entities)) FROM items
    WHERE id IN (SELECT value FROM json_each(?3))), 0), ?4 WHERE true
  ON CONFLICT (name) DO UPDATE SET used = counters.used + excluded.used, cap = excluded.cap`;
// A repair's share of a day: one in twenty of what was there before today's repairs.
const CHARGE_REPAIR = `INSERT INTO counters (name, used, cap)
  VALUES (?1, ?2, max(1, ((SELECT count(*) FROM items) + (SELECT count(*) FROM days)) / 20))
  ON CONFLICT (name) DO UPDATE SET used = counters.used + excluded.used,
    cap = max(1, ((SELECT count(*) FROM items) + (SELECT count(*) FROM days) + counters.used) / 20)`;

const inList = (db, sql, keys) => db.prepare(sql).bind(JSON.stringify(keys)).all().then((r) => r.results);

async function storedItems(db, keys) {
  if (!keys.length) return new Map();
  const rows = await inList(db, "SELECT id, hash, window_day FROM items WHERE id IN (SELECT value FROM json_each(?1))", keys);
  return new Map(rows.map((row) => [row.id, row]));
}

async function storedDays(db, keys) {
  if (!keys.length) return new Map();
  const rows = await inList(db, "SELECT day, hash FROM days WHERE day IN (SELECT value FROM json_each(?1))", keys);
  return new Map(rows.map((row) => [row.day, row]));
}

// Removals that age does not explain. They are refused, except in a repair I start by hand, and then only a few a day
// (the daily share is checked inside the transaction). Returns how many there are.
function unexplainedRemovals(batch, items, days, { now, windowDays, repair }) {
  const limit = addDays(istanbulDay(now), 2 - windowDays);          // one day of slack for clocks around midnight
  const cutoff = batch.window.from < limit ? batch.window.from : limit;
  const unexplained = batch.remove.items.filter((key) => items.has(key) && items.get(key).window_day >= cutoff).length
    + batch.remove.days.filter((key) => days.has(key) && key !== UNKNOWN_DAY && key >= cutoff).length;
  if (unexplained && !repair) throw new Refused(409, "removal_refused");
  return unexplained;
}

// A refusal raised by the schema inside a transaction, as the answer to give; any other error stays what it is.
function refusal(error) {
  const code = Object.keys(REFUSALS).find((word) => new RegExp(`\\b${word}\\b`).test(String(error?.message)));
  return code ? new Refused(REFUSALS[code], CODE[code] || code) : error;
}

export async function arrived(db, syncId, batchId) {
  return Boolean(await db.prepare("SELECT 1 AS n FROM sync_batches WHERE sync_id = ?1 AND batch_id = ?2")
    .bind(syncId, batchId).first());
}

// The same batch of the same sync again: nothing is written, and the answer is that it was taken.
export const AGAIN = (batch) => ({ written: 0,
  unchanged: batch.items.length + batch.days.length + batch.remove.items.length + batch.remove.days.length, duplicate: true });

export async function applyBatch(db, batch, { now, size, repair, windowDays, writeLimit, maxDbBytes }) {
  const syncId = batch.generated_at;
  const items = await storedItems(db, [...batch.items.map((item) => item.id), ...batch.remove.items]);
  const days = await storedDays(db, [...batch.days.map((day) => day.day), ...batch.remove.days]);
  const unexplained = unexplainedRemovals(batch, items, days, { now, windowDays, repair });
  if ((batch.items.length || batch.days.length) && size > maxDbBytes) throw new Refused(507, "storage_full");

  const statements = [], replaced = [];
  let cost = COST.batch, written = 0, unchanged = 0;
  for (const item of batch.items) {
    const hash = await sha256(canonical(item));
    if (items.get(item.id)?.hash === hash) { unchanged += 1; continue; }
    const sortAt = item.published_at || item.first_seen_at;
    statements.push(
      db.prepare(UPSERT_ITEM).bind(item.id, sortAt, istanbulDay(new Date(sortAt)), item.source, item.url, item.title,
        item.published_at, item.first_seen_at, item.day, item.text_status, item.summary_status, item.summary_en,
        item.summary_tr, JSON.stringify(item.tags), JSON.stringify(item.entities), hash, syncId),
      db.prepare(CLEAR_ENTITIES).bind(item.id, syncId),
      db.prepare(ADD_ENTITIES).bind(item.id, syncId, sortAt, JSON.stringify(item.entities)));
    replaced.push(item.id);
    cost += COST.item(item.entities.length);
    written += 1;
  }
  for (const day of batch.days) {
    const hash = await sha256(canonical(day));
    if (days.get(day.day)?.hash === hash) { unchanged += 1; continue; }
    statements.push(db.prepare(UPSERT_DAY).bind(day.day, day.items, JSON.stringify(day), hash, syncId));
    cost += COST.day;
    written += 1;
  }
  for (const key of batch.remove.items.filter((id) => items.has(id))) {
    statements.push(db.prepare(DROP_ENTITIES).bind(key, syncId),
      db.prepare("DELETE FROM items WHERE id = ?1 AND sync_id <= ?2").bind(key, syncId));
    replaced.push(key);
    cost += COST.itemRemoved;
    written += 1;
  }
  for (const key of batch.remove.days.filter((day) => days.has(day))) {
    statements.push(db.prepare("DELETE FROM days WHERE day = ?1 AND sync_id <= ?2").bind(key, syncId));
    cost += COST.day;
    written += 1;
  }

  const today = now.toISOString().slice(0, 10);          // D1 counts its day in UTC
  const records = batch.items.length + batch.days.length + batch.remove.items.length + batch.remove.days.length;
  // the guards run first, so the cost of what is about to be replaced is read before it changes
  const guards = [
    db.prepare(RECORD_BATCH).bind(syncId, batch.batch_id, records),
    db.prepare(CHARGE_WRITES).bind(`write:${today}`, cost + (unexplained ? COST.repair : 0), JSON.stringify(replaced), writeLimit),
    ...(unexplained ? [db.prepare(CHARGE_REPAIR).bind(`repair:${today}`, unexplained)] : []),
  ];
  try {
    await db.batch([...guards, ...statements, db.prepare(WATERMARK).bind(syncId)]);
  } catch (error) {
    if (await arrived(db, syncId, batch.batch_id)) return AGAIN(batch);          // its twin got there first
    throw refusal(error);
  }
  return { written, unchanged };
}

async function completed(db, syncId) {
  return db.prepare("SELECT batches, records, window_from, window_to, health FROM syncs "
    + "WHERE sync_id = ?1 AND completed_at IS NOT NULL").bind(syncId).first();
}

// True when this commit is the one that already completed the sync, false when the sync is not completed. A completed sync
// accepts nothing else.
export async function alreadyCompleted(db, commit) {
  const row = await completed(db, commit.sync_id);
  if (!row) return false;
  if (commit.complete && row.batches === commit.batches && row.records === commit.records
    && row.window_from === commit.window.from && row.window_to === commit.window.to
    && row.health === JSON.stringify(commit.health)) return true;
  throw new Refused(409, "sync_closed");
}

export async function commitSync(db, commit, { now }) {
  const at = stamp(now);
  const today = now.toISOString().slice(0, 10);
  const old = stamp(new Date(now.getTime() - KEEP_DAYS * 86400000));
  try {
    await db.batch([
      db.prepare(`INSERT INTO syncs (sync_id, started_at, completed_at, batches, records, window_from, window_to, health)
          VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)
          ON CONFLICT (sync_id) DO UPDATE SET completed_at = excluded.completed_at, batches = excluded.batches,
            records = excluded.records, window_from = excluded.window_from, window_to = excluded.window_to,
            health = excluded.health`)
        .bind(commit.sync_id, at, commit.complete ? at : null, commit.batches, commit.records, commit.window.from,
          commit.window.to, JSON.stringify(commit.health)),
      db.prepare(WATERMARK).bind(commit.sync_id),
      db.prepare("DELETE FROM syncs WHERE started_at < ?1").bind(old),
      db.prepare("DELETE FROM sync_batches WHERE sync_id < ?1").bind(old),
      db.prepare("DELETE FROM counters WHERE name GLOB 'write:*' AND name < ?1").bind(`write:${today}`),
      db.prepare("DELETE FROM counters WHERE name GLOB 'repair:*' AND name < ?1").bind(`repair:${today}`),
    ]);
  } catch (error) {
    if (await alreadyCompleted(db, commit)) return;          // its twin got there first
    throw refusal(error);
  }
}

export async function chargedToday(db, now) {
  const row = await db.prepare("SELECT used FROM counters WHERE name = ?1").bind(`write:${now.toISOString().slice(0, 10)}`).first();
  return row ? row.used : 0;
}

// Ids and hashes only, for comparing the two copies. No news text leaves through this Worker.
export async function manifest(db, kind, after) {
  const sql = kind === "items"
    ? "SELECT id AS key, hash, window_day FROM items WHERE id > ?1 ORDER BY id LIMIT ?2"
    : "SELECT day AS key, hash, day AS window_day FROM days WHERE day > ?1 ORDER BY day LIMIT ?2";
  const rows = (await db.prepare(sql).bind(after, MANIFEST_PAGE).all()).results;
  return { rows: rows.map((r) => [r.key, r.hash, r.window_day]), next: rows.length === MANIFEST_PAGE ? rows.at(-1).key : null };
}
