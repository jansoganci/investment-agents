// radar.v2 and radar.sync.v2 as the receiver reads them. `shared/radar/export_v2/contract.py` is the authority; both sides are
// tested against the same cases (tests/radar/export_v2/fixtures/contract_cases.json).

import { ContractError, isDay, isTime, HEX32 } from "../contract.js";

export const VERSION = "radar.v2";
export const SYNC_VERSION = "radar.sync.v2";
export const SCHEMA_VERSION = 2;
export const MAX_RECORDS = 10;

const BATCH_FIELDS = ["contract", "batch_id", "generated_at", "window", "events", "analyses", "remove"];
const WINDOW_FIELDS = ["days", "from", "to"];
const REMOVE_FIELDS = ["events", "analyses"];
const REMOVAL_FIELDS = ["id", "reason"];
const EVENT_FIELDS = ["id", "day", "first_day", "first_article_id", "confidence", "uncertainty", "articles", "related",
  "entities", "claims", "signals", "rules_version", "analyzed_at"];
const UNCERTAINTY_FIELDS = ["articles", "sources", "counted_signals", "uncounted_signals", "flagged_claims", "truncated"];
const LINK_FIELDS = ["article_id", "relation", "decided_by"];
const ENTITY_FIELDS = ["type", "key", "label", "role", "evidence"];
const CLAIM_FIELDS = ["claim", "article_id", "kind", "attribution", "state", "reading", "effect", "cause", "metric", "change",
  "happened_on", "verdict", "flags"];
const SIGNAL_FIELDS = ["family", "entity", "metric", "direction", "status", "counted", "basis", "via", "confidence", "claims"];
const ANALYSIS_FIELDS = ["article_id", "day", "status", "stale", "analyzed_at", "attempted_at", "article_kind",
  "prompt_version", "schema_version", "counts", "events", "entities", "claims", "signals", "truncated"];
const COUNT_FIELDS = ["accepted", "flagged", "rejected"];
const COMMIT_FIELDS = ["contract", "sync_id", "complete", "window", "batches", "records", "health"];
const HEALTH_FIELDS = ["last_analyzed_at", "analyzed", "waiting_link", "failed", "no_text", "pending", "not_analyzed",
  "paused_until", "rules_version", "prompt_version", "schema_version"];

const COUNTED_FAMILIES = ["observed", "supply_pressure", "demand_pressure", "inventory_pressure", "reported"];
const FAMILIES = [...COUNTED_FAMILIES, "forecast", "hypothesis", "unconfirmed"];
const STATUSES = ["confirmed", "forecast", "hypothesis", "planned", "allegation", "capacity", "unconfirmed"];
const BASES = ["reported", "observed", "rule", "hypothesis"];
const VIAS = ["supply", "demand", "inventory", "observed"];
const DIRECTIONS = ["positive", "negative", "neutral", "mixed", "unknown"];
const CONFIDENCES = ["low", "medium", "high"];
const RELATIONS = ["first", "development", "same_report", "related"];
const DECIDERS = ["code", "model", "user"];
const EVIDENCE = ["quote", "context", "topic", "unchecked"];
const ENTITY_TYPES = ["company", "commodity", "sector", "region"];
const ROLES = ["subject", "direct", "supplier", "customer", "competitor", "source_analyst"];
const CLAIM_KINDS = ["driver", "observation", "figure", "statement"];
const ATTRIBUTIONS = ["fact", "forecast", "allegation"];
const STATES = ["happened", "planned", "proposed", "forecast"];
const READINGS = ["stated", "inferred"];
const EFFECTS = ["supply_up", "supply_down", "demand_up", "demand_down", "inventory_up", "inventory_down", "input_cost_up",
  "input_cost_down", "selling_price_up", "selling_price_down", "pricing_power_up", "pricing_power_down", "capex_up",
  "capex_down", "none"];
const CAUSES = ["disruption", "capacity", "regulation_trade", "quota", "weather", "geopolitics", "monetary", "currency",
  "substitution", "technology", "labour", "other"];
const METRICS = ["price", "supply_volume", "demand_volume", "inventory", "input_cost", "selling_price", "margin", "revenue",
  "capex", "capacity"];
const CHANGES = ["up", "down", "unchanged", "mixed", "unknown"];
const VERDICTS = ["accepted", "flagged"];
const ANALYSIS_STATUSES = ["analyzed", "waiting_link", "failed", "no_text", "pending"];
const ARTICLE_KINDS = ["driver", "price_only", "corporate", "policy", "forecast_report", "bulletin", "other"];
const REMOVE_REASONS = ["expired", "retracted"];

const MAX_KEY = 100, MAX_LABEL = 100;
const MAX_LINKS = 100, MAX_RELATED = 20, MAX_ENTITIES = 40, MAX_CLAIMS = 100, MAX_SIGNALS = 60, MAX_EVENTS = 100, MAX_FLAGS = 20;

const ARTICLE_ID = /^[0-9a-f]{64}$/;
const EVENT_ID = /^ev_[0-9a-f]{20}$/;
const FLAG = /^[a-z][a-z0-9_]{0,39}$/;
const ENTITY_KEY = /^(company|commodity|region|sector):[^\x00-\x1f]+$/u;
const SIGNAL_ENTITY = /^(company|commodity|region|sector|group):[^\x00-\x1f]+$/u;

function need(condition, what) {
  if (!condition) throw new ContractError(what);
}

function record(value, fields, name) {
  need(value !== null && typeof value === "object" && !Array.isArray(value), name);
  const keys = Object.keys(value);
  need(keys.length === fields.length && keys.every((key, i) => key === fields[i]), `${name} fields`);
}

function list(value, limit, name) {
  need(Array.isArray(value) && value.length <= limit, name);
  return value;
}

const oneOf = (value, allowed, name, optional = false) => need((optional && value === null) || allowed.includes(value), name);
const match = (value, pattern, name, limit = 200) =>
  need(typeof value === "string" && pattern.test(value) && [...value].length <= limit, name);
const count = (value, name) => need(Number.isInteger(value) && value >= 0, name);
const flag = (value, name) => need(typeof value === "boolean", name);
const day = (value, name, optional = false) => need((optional && value === null) || isDay(value), name);
const time = (value, name, optional = false) => need((optional && value === null) || isTime(value), name);

function entity(e) {
  record(e, ENTITY_FIELDS, "entity");
  oneOf(e.type, ENTITY_TYPES, "entity type");
  match(e.key, ENTITY_KEY, "entity key", MAX_KEY);
  need(e.key.startsWith(`${e.type}:`), "entity key and type");
  need(typeof e.label === "string" && e.label.length > 0 && [...e.label].length <= MAX_LABEL, "entity label");
  oneOf(e.role, ROLES, "role");
  oneOf(e.evidence, EVIDENCE, "evidence");
}

function claim(c) {
  record(c, CLAIM_FIELDS, "claim");
  count(c.claim, "claim");
  match(c.article_id, ARTICLE_ID, "claim article");
  oneOf(c.kind, CLAIM_KINDS, "kind");
  oneOf(c.attribution, ATTRIBUTIONS, "attribution");
  oneOf(c.state, STATES, "state", true);
  oneOf(c.reading, READINGS, "reading", true);
  oneOf(c.effect, EFFECTS, "effect", true);
  oneOf(c.cause, CAUSES, "cause", true);
  oneOf(c.metric, METRICS, "metric", true);
  oneOf(c.change, CHANGES, "change", true);
  day(c.happened_on, "happened_on", true);
  oneOf(c.verdict, VERDICTS, "verdict");
  for (const value of list(c.flags, MAX_FLAGS, "flags")) match(value, FLAG, "flag");
}

function signal(s) {
  record(s, SIGNAL_FIELDS, "signal");
  oneOf(s.family, FAMILIES, "family");
  match(s.entity, SIGNAL_ENTITY, "signal entity", MAX_KEY);
  oneOf(s.metric, METRICS, "metric");
  oneOf(s.direction, DIRECTIONS, "direction");
  oneOf(s.status, STATUSES, "status");
  flag(s.counted, "counted");
  oneOf(s.basis, BASES, "basis");
  oneOf(s.via, VIAS, "via", true);
  oneOf(s.confidence, CONFIDENCES, "confidence");
  for (const ref of list(s.claims, MAX_CLAIMS, "signal claims")) count(ref, "claim reference");
  // a forecast, a hypothesis or an unconfirmed report can never sit in a column of facts
  need(s.counted === COUNTED_FAMILIES.includes(s.family), "counted and family");
  need(COUNTED_FAMILIES.includes(s.family) === (s.status === "confirmed"), "family and status");
  need((s.family === "forecast") === (s.status === "forecast"), "forecast");
  need((s.family === "hypothesis") === (s.status === "hypothesis"), "hypothesis");
}

// The entity key a signal stands on: a group's signal (`group:producers:copper`) stands on its commodity.
const subjectOf = (name) => (name.startsWith("group:") ? `commodity:${name.split(":").slice(2).join(":")}` : name);

function common(r) {
  for (const e of list(r.entities, MAX_ENTITIES, "entities")) entity(e);
  for (const c of list(r.claims, MAX_CLAIMS, "claims")) claim(c);
  const refs = new Set(r.claims.map((c) => c.claim));
  need(refs.size === r.claims.length, "a claim is listed twice");
  const keys = new Set(r.entities.map((e) => e.key));
  for (const s of list(r.signals, MAX_SIGNALS, "signals")) {
    signal(s);
    need(s.claims.length > 0 && s.claims.every((ref) => refs.has(ref)),
      "a signal points at a claim the record does not hold");
    need(keys.has(subjectOf(s.entity)), "a signal stands on an entity the record does not hold");
  }
}

function checkEvent(event) {
  record(event, EVENT_FIELDS, "event");
  match(event.id, EVENT_ID, "event id");
  day(event.day, "day");
  day(event.first_day, "first_day");
  need(event.first_day <= event.day, "first_day");
  if (event.first_article_id !== null) match(event.first_article_id, ARTICLE_ID, "first_article_id");
  oneOf(event.confidence, CONFIDENCES, "confidence");
  record(event.uncertainty, UNCERTAINTY_FIELDS, "uncertainty");
  for (const name of UNCERTAINTY_FIELDS.slice(0, -1)) count(event.uncertainty[name], name);
  flag(event.uncertainty.truncated, "truncated");
  for (const link of list(event.articles, MAX_LINKS, "articles")) {
    record(link, LINK_FIELDS, "link");
    match(link.article_id, ARTICLE_ID, "linked article");
    oneOf(link.relation, RELATIONS, "relation");
    oneOf(link.decided_by, DECIDERS, "decided_by");
  }
  need(new Set(event.articles.map((l) => l.article_id)).size === event.articles.length, "an article is linked twice");
  for (const other of list(event.related, MAX_RELATED, "related")) match(other, EVENT_ID, "related event");
  common(event);
  const listed = new Set(event.articles.map((l) => l.article_id));
  need(event.claims.every((c) => listed.has(c.article_id)), "a claim's article is not listed");
  const counted = event.signals.filter((s) => s.counted).length;
  need(event.uncertainty.counted_signals === counted
    && event.uncertainty.uncounted_signals === event.signals.length - counted, "signal counts");
  need(event.uncertainty.flagged_claims === event.claims.filter((c) => c.verdict === "flagged").length, "flagged_claims");
  count(event.rules_version, "rules_version");
  time(event.analyzed_at, "analyzed_at", true);
}

function checkAnalysis(analysis) {
  record(analysis, ANALYSIS_FIELDS, "analysis");
  match(analysis.article_id, ARTICLE_ID, "article id");
  day(analysis.day, "day");
  oneOf(analysis.status, ANALYSIS_STATUSES, "status");
  flag(analysis.stale, "stale");
  time(analysis.analyzed_at, "analyzed_at", true);
  time(analysis.attempted_at, "attempted_at", true);
  oneOf(analysis.article_kind, ARTICLE_KINDS, "article_kind", true);
  for (const name of ["prompt_version", "schema_version"]) if (analysis[name] !== null) count(analysis[name], name);
  record(analysis.counts, COUNT_FIELDS, "counts");
  for (const name of COUNT_FIELDS) count(analysis.counts[name], name);
  for (const event of list(analysis.events, MAX_EVENTS, "events")) match(event, EVENT_ID, "event id");
  common(analysis);
  need(analysis.claims.every((c) => c.article_id === analysis.article_id), "a claim of another article");
  flag(analysis.truncated, "truncated");
}

function checkWindow(window) {
  record(window, WINDOW_FIELDS, "window");
  need(Number.isInteger(window.days) && window.days >= 1 && isDay(window.from) && isDay(window.to) && window.from <= window.to,
    "window");
}

export const recordCount = (batch) =>
  batch.events.length + batch.analyses.length + batch.remove.events.length + batch.remove.analyses.length;

export function checkBatch(batch, maxRecords = MAX_RECORDS) {
  record(batch, BATCH_FIELDS, "batch");
  need(batch.contract === VERSION, "contract");
  match(batch.batch_id, HEX32, "batch_id");
  time(batch.generated_at, "generated_at");
  checkWindow(batch.window);
  for (const event of list(batch.events, maxRecords, "events")) checkEvent(event);
  for (const analysis of list(batch.analyses, maxRecords, "analyses")) checkAnalysis(analysis);
  record(batch.remove, REMOVE_FIELDS, "remove");
  for (const [kind, pattern] of [["events", EVENT_ID], ["analyses", ARTICLE_ID]]) {
    for (const removal of list(batch.remove[kind], maxRecords, `remove.${kind}`)) {
      record(removal, REMOVAL_FIELDS, "removal");
      match(removal.id, pattern, "removed id");
      oneOf(removal.reason, REMOVE_REASONS, "reason");
    }
  }
  const records = recordCount(batch);
  need(records > 0 && records <= maxRecords, "records in one batch");
}

export function checkCommit(commit) {
  record(commit, COMMIT_FIELDS, "commit");
  need(commit.contract === SYNC_VERSION, "contract");
  time(commit.sync_id, "sync_id");
  flag(commit.complete, "complete");
  checkWindow(commit.window);
  count(commit.batches, "batches");
  count(commit.records, "records");
  const health = commit.health;
  record(health, HEALTH_FIELDS, "health");
  time(health.last_analyzed_at, "last_analyzed_at", true);
  time(health.paused_until, "paused_until", true);
  for (const name of ["analyzed", "waiting_link", "failed", "no_text", "pending", "not_analyzed", "rules_version"]) {
    count(health[name], name);
  }
  for (const name of ["prompt_version", "schema_version"]) if (health[name] !== null) count(health[name], name);
}
