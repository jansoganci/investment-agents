// radar.v1 and radar.sync.v1 as the receiver reads them. `shared/radar/contract.py` is the authority; both sides are tested
// against the same cases (tests/radar/fixtures/contract_cases.json).

export const VERSION = "radar.v1";
export const SYNC_VERSION = "radar.sync.v1";
export const MAX_RECORDS = 25;
export const MAX_BYTES = 256 * 1024;

const BATCH_FIELDS = ["contract", "batch_id", "generated_at", "window", "items", "days", "remove"];
const WINDOW_FIELDS = ["days", "from", "to"];
const REMOVE_FIELDS = ["items", "days"];
const ITEM_FIELDS = ["id", "source", "url", "title", "published_at", "first_seen_at", "day", "text_status", "summary_status",
  "summary_en", "summary_tr", "tags", "entities"];
const ENTITY_FIELDS = ["type", "key", "label", "us_listed"];
const DAY_FIELDS = ["day", "items", "by_source", "by_entity", "scans"];
const SOURCE_COUNT_FIELDS = ["source", "items"];
const ENTITY_COUNT_FIELDS = ["type", "key", "us_listed", "items"];
const SCAN_COUNT_FIELDS = ["source", "outcome", "count"];
const COMMIT_FIELDS = ["contract", "sync_id", "complete", "window", "batches", "records", "health"];
const HEALTH_FIELDS = ["sources", "pending_translations"];
const HEALTH_SOURCE_FIELDS = ["source", "last_scan_at", "outcome"];

const ENTITY_TYPES = ["company", "commodity", "sector", "region", "theme", "macro"];
const TEXT_STATUSES = ["full", "cut"];
const SUMMARY_STATUSES = ["ready", "pending", "failed", "none"];
const SCAN_OUTCOMES = ["not_attempted", "running", "complete", "partial", "failed"];
export const UNKNOWN_DAY = "unknown";

const MAX_TITLE = 500, MAX_SUMMARY = 600, MAX_NAME = 100, MAX_TAGS = 30, MAX_ENTITIES = 40, MAX_URL = 1000, MAX_SOURCES = 20;
const ID = /^[0-9a-f]{64}$/;
export const HEX32 = /^[0-9a-f]{32}$/;
const URL_PLAIN = /^https?:\/\/[^/\s?#@]+(\/[^\s?#]*)?$/u;

export class ContractError extends Error {}

function need(condition, what) {
  if (!condition) throw new ContractError(what);
}

function record(value, fields, name) {
  need(value !== null && typeof value === "object" && !Array.isArray(value), name);
  const keys = Object.keys(value);
  need(keys.length === fields.length && keys.every((key, i) => key === fields[i]), `${name} fields`);
}

function list(value, name) {
  need(Array.isArray(value), name);
  return value;
}

// Length in characters (code points), as Python counts it.
function text(value, limit, name, optional = false) {
  if (optional && value === null) return;
  need(typeof value === "string" && value.length > 0 && [...value].length <= limit, name);
}

function count(value, name) {
  need(Number.isInteger(value) && value >= 0, name);
}

export function isDay(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return false;
  const at = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(at.getTime()) && at.toISOString().slice(0, 10) === value;
}

export function isTime(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(value) || value.startsWith("0000")) return false;
  const at = new Date(value);
  return !Number.isNaN(at.getTime()) && at.toISOString() === value.replace("Z", ".000Z");
}

function checkItem(item) {
  record(item, ITEM_FIELDS, "item");
  need(typeof item.id === "string" && ID.test(item.id), "item id");
  text(item.source, MAX_NAME, "source");
  text(item.url, MAX_URL, "url");
  need(URL_PLAIN.test(item.url), "url");
  text(item.title, MAX_TITLE, "title", true);
  need(item.published_at === null || isTime(item.published_at), "published_at");
  need(isTime(item.first_seen_at), "first_seen_at");
  need(item.day === null || isDay(item.day), "day");
  need((item.day === null) === (item.published_at === null), "day and published_at");
  need(TEXT_STATUSES.includes(item.text_status), "text_status");
  const status = item.summary_status;
  need(SUMMARY_STATUSES.includes(status), "summary_status");
  text(item.summary_en, MAX_SUMMARY, "summary_en", true);
  text(item.summary_tr, MAX_SUMMARY, "summary_tr", true);
  need((item.summary_en === null) === (status === "none"), "summary_en and summary_status");
  need((item.summary_tr !== null) === (status === "ready"), "summary_tr and summary_status");
  need(list(item.tags, "tags").length <= MAX_TAGS, "tags");
  for (const tag of item.tags) text(tag, MAX_NAME, "tag");
  need(list(item.entities, "entities").length <= MAX_ENTITIES, "entities");
  const seen = new Set();
  for (const entity of item.entities) {
    record(entity, ENTITY_FIELDS, "entity");
    need(ENTITY_TYPES.includes(entity.type), "entity type");
    text(entity.key, MAX_NAME, "entity key");
    text(entity.label, MAX_NAME, "entity label");
    const us = entity.us_listed;
    need(us === null || (entity.type === "company" && typeof us === "boolean"), "us_listed");
    seen.add(JSON.stringify([entity.type, entity.key, us]));
  }
  need(seen.size === item.entities.length, "an entity is listed twice");
}

function checkDay(day) {
  record(day, DAY_FIELDS, "day record");
  need(day.day === UNKNOWN_DAY || isDay(day.day), "day");
  count(day.items, "items");
  for (const row of list(day.by_source, "by_source")) {
    record(row, SOURCE_COUNT_FIELDS, "by_source");
    text(row.source, MAX_NAME, "source");
    count(row.items, "items");
  }
  for (const row of list(day.by_entity, "by_entity")) {
    record(row, ENTITY_COUNT_FIELDS, "by_entity");
    need(ENTITY_TYPES.includes(row.type), "entity type");
    text(row.key, MAX_NAME, "entity key");
    need(row.us_listed === null || typeof row.us_listed === "boolean", "us_listed");
    count(row.items, "items");
  }
  for (const row of list(day.scans, "scans")) {
    record(row, SCAN_COUNT_FIELDS, "scans");
    text(row.source, MAX_NAME, "source");
    need(SCAN_OUTCOMES.includes(row.outcome), "scan outcome");
    count(row.count, "count");
  }
}

function checkWindow(window) {
  record(window, WINDOW_FIELDS, "window");
  need(Number.isInteger(window.days) && window.days >= 1 && isDay(window.from) && isDay(window.to) && window.from <= window.to,
    "window");
}

export function checkBatch(batch, maxRecords = MAX_RECORDS) {
  record(batch, BATCH_FIELDS, "batch");
  need(batch.contract === VERSION, "contract");
  need(typeof batch.batch_id === "string" && HEX32.test(batch.batch_id), "batch_id");
  need(isTime(batch.generated_at), "generated_at");
  checkWindow(batch.window);
  for (const item of list(batch.items, "items")) checkItem(item);
  for (const day of list(batch.days, "days")) checkDay(day);
  record(batch.remove, REMOVE_FIELDS, "remove");
  for (const key of list(batch.remove.items, "remove.items")) need(typeof key === "string" && ID.test(key), "removed item id");
  for (const key of list(batch.remove.days, "remove.days")) need(key === UNKNOWN_DAY || isDay(key), "removed day");
  const records = batch.items.length + batch.days.length + batch.remove.items.length + batch.remove.days.length;
  need(records > 0 && records <= maxRecords, "records in one batch");
}

export function checkCommit(commit) {
  record(commit, COMMIT_FIELDS, "commit");
  need(commit.contract === SYNC_VERSION, "contract");
  need(isTime(commit.sync_id), "sync_id");
  need(typeof commit.complete === "boolean", "complete");
  checkWindow(commit.window);
  count(commit.batches, "batches");
  count(commit.records, "records");
  record(commit.health, HEALTH_FIELDS, "health");
  need(list(commit.health.sources, "sources").length <= MAX_SOURCES, "sources");
  for (const row of commit.health.sources) {
    record(row, HEALTH_SOURCE_FIELDS, "source");
    text(row.source, MAX_NAME, "source");
    need(row.last_scan_at === null || isTime(row.last_scan_at), "last_scan_at");
    need(SCAN_OUTCOMES.includes(row.outcome), "outcome");
  }
  count(commit.health.pending_translations, "pending_translations");
}

// The same bytes as Python's json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":")).
export function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value !== null && typeof value === "object") {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

export async function sha256(value) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}
