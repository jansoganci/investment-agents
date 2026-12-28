// The radar.v2 routes by themselves. No package, no account, no network: node --test worker.test.mjs

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createEntry } from "../../../cloud/radar-ingest/src/enrichment/entry.js";
import { checkBatch, checkCommit } from "../../../cloud/radar-ingest/src/enrichment/contract.js";
import { canonical, sha256, ContractError } from "../../../cloud/radar-ingest/src/contract.js";
import { CLIENT, HOST, makeAccess, makeD1, makeEnv } from "../../../cloud/radar-ingest/test/helpers.js";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const EXAMPLE = JSON.parse(read("./fixtures/consumer_example.json"));
const CASES = JSON.parse(read("./fixtures/contract_cases.json"));
const MIGRATION = read("../../../cloud/radar-ingest/src/enrichment/migrations/0002_enrichment.sql");
const SOURCE = "0123456789abcdef0123456789abcdef";
const NOW = new Date("2026-12-27T18:00:00Z");

function edited(doc, edits) {
  const out = structuredClone(doc);
  for (const [path, value] of edits) {
    const parts = path.split(".");
    const last = parts.pop();
    let node = out;
    for (const part of parts) node = node[part];
    node[last] = value;
  }
  return out;
}

for (const [on, check] of [["batch", checkBatch], ["commit", checkCommit]]) {
  for (const item of CASES[on]) {
    test(`contract, ${on}: ${item.name}`, () => {
      const doc = edited(on === "batch" ? EXAMPLE.batches[0] : EXAMPLE.commit, item.set);
      if (item.ok) check(doc);
      else assert.throws(() => check(doc), ContractError);
    });
  }
}

async function setup({ migrate = true, claim = true } = {}) {
  const DB = makeD1();
  if (migrate) DB.raw.exec(MIGRATION);
  if (claim) DB.raw.prepare("INSERT INTO meta (key, value) VALUES ('source_id', ?)").run(SOURCE);
  const access = await makeAccess(() => NOW);
  const env = makeEnv(DB);
  const handler = createEntry({ now: () => NOW, loadCerts: access.loadCerts });
  const call = async (method, path, body, { headers = {}, token, host = HOST } = {}) => {
    const init = { method, headers: { "cf-access-jwt-assertion": token ?? await access.token(), "x-radar-source": SOURCE, ...headers } };
    if (body !== undefined) init.body = JSON.stringify(body);
    const answer = await handler.fetch(new Request(`http://${host}${path}`, init), env);
    return [answer.status, await answer.json()];
  };
  const count = (table) => DB.raw.prepare(`SELECT count(*) AS n FROM ${table}`).get().n;
  return { DB, env, call, count };
}

async function sealed(batch) {
  const out = structuredClone(batch);
  out.batch_id = (await sha256(canonical(["radar.v2", out.events, out.analyses, out.remove]))).slice(0, 32);
  return out;
}

const STATE = "/v2/enrichment/state", BATCHES = "/v2/enrichment/batches", COMMIT = "/v2/enrichment/commit";

test("the guards are radar.v1's: token, host, settings, pause, database", async () => {
  const { DB, env, call, count } = await setup();
  const [first] = EXAMPLE.batches;
  assert.equal((await call("GET", STATE, undefined, { token: "a.b.c" }))[0], 401);
  assert.equal((await call("GET", STATE, undefined, { host: "other.example.test" }))[0], 404);
  assert.equal((await call("POST", BATCHES, first, { headers: { "x-radar-source": "f".repeat(32) } }))[1].error, "wrong_source");
  DB.raw.exec("UPDATE meta SET value = '1' WHERE key = 'enrich_paused'");
  assert.equal((await call("POST", BATCHES, first))[1].error, "paused");
  assert.equal((await call("GET", "/v1/state"))[1].paused, false);          // radar.v1 is not paused by it
  DB.raw.exec("UPDATE meta SET value = '0' WHERE key = 'enrich_paused'");
  DB.raw.exec("UPDATE meta SET value = '1' WHERE key = 'paused'");
  assert.equal((await call("POST", BATCHES, first))[1].error, "paused");
  delete env.ACCESS_AUD;
  assert.equal((await call("GET", STATE))[1].error, "config");
  assert.equal(count("events"), 0);
});

test("without the migration the routes answer 'schema' and radar.v1 works", async () => {
  const { call } = await setup({ migrate: false });
  assert.deepEqual(await call("GET", STATE), [503, { error: "schema" }]);
  assert.equal((await call("GET", "/v1/state"))[0], 200);
});

test("an unbound copy takes nothing", async () => {
  const { call } = await setup({ claim: false });
  assert.equal((await call("POST", BATCHES, EXAMPLE.batches[0]))[1].error, "not_initialised");
});

test("the example arrives once; again it writes nothing; unknown routes are 404", async () => {
  const { call, count, DB } = await setup();
  for (const batch of EXAMPLE.batches) assert.equal((await call("POST", BATCHES, batch))[0], 200);
  const held = () => ["events", "event_articles", "event_entities", "analyses", "signals"].map(count);
  assert.deepEqual(held(), [2, 3, 3, 5, 9]);
  const charged = DB.raw.prepare("SELECT name, used FROM counters ORDER BY name").all();
  const [, again] = await call("POST", BATCHES, EXAMPLE.batches[0]);
  assert.equal(again.duplicate, true);
  assert.deepEqual(DB.raw.prepare("SELECT name, used FROM counters ORDER BY name").all(), charged);
  assert.deepEqual(charged.map((r) => r.name), ["write:2026-12-27", "write:enrich:2026-12-27"]);
  assert.equal((await call("POST", COMMIT, EXAMPLE.commit))[0], 200);
  assert.equal((await call("POST", COMMIT, EXAMPLE.commit))[0], 200);
  assert.equal((await call("GET", STATE))[1].last_complete.sync_id, EXAMPLE.commit.sync_id);
  assert.equal((await call("GET", "/v2/enrichment/events"))[0], 404);          // no route serves news
  assert.equal((await call("GET", "/v2/other"))[0], 404);
});

test("a commit must add up, and a completed or older sync takes nothing more", async () => {
  const { call } = await setup();
  assert.equal((await call("POST", BATCHES, EXAMPLE.batches[0]))[0], 200);
  assert.equal((await call("POST", COMMIT, EXAMPLE.commit))[1].error, "incomplete");          // one batch never arrived
  assert.equal((await call("POST", BATCHES, EXAMPLE.batches[1]))[0], 200);
  assert.equal((await call("POST", COMMIT, EXAMPLE.commit))[0], 200);
  const late = await sealed({ ...EXAMPLE.batches[0], analyses: [] });
  assert.equal((await call("POST", BATCHES, late))[1].error, "sync_closed");
  const older = await sealed({ ...late, generated_at: "2026-12-27T17:00:00Z" });
  assert.equal((await call("POST", BATCHES, older))[1].error, "stale");
});

test("a batch whose content does not match its id, or that holds a quotation, is refused", async () => {
  const { call, count } = await setup();
  const [first] = EXAMPLE.batches;
  assert.equal((await call("POST", BATCHES, { ...first, batch_id: "0".repeat(32) }))[0], 422);
  const leak = structuredClone(first);
  leak.events[0].claims[0].quote = "Örnek alıntı";
  assert.equal((await call("POST", BATCHES, await sealed(leak)))[0], 422);
  assert.equal(count("events"), 0);
});

test("the daily shares hold: over either, the whole batch is refused", async () => {
  for (const name of ["DAILY_WRITE_LIMIT", "ENRICH_DAILY_WRITE_LIMIT"]) {
    const { env, call, count } = await setup();
    env[name] = "20";
    assert.equal((await call("POST", BATCHES, EXAMPLE.batches[0]))[1].error, "write_budget");
    assert.deepEqual([count("events"), count("signals"), count("enrich_batches"), count("counters")], [0, 0, 0, 0]);
  }
});

test("over the size limit only removals are taken", async () => {
  const { env, call } = await setup();
  env.ENRICH_MAX_DB_BYTES = "1";
  assert.equal((await call("POST", BATCHES, EXAMPLE.batches[0]))[1].error, "storage_full");
});

test("'expired' is believed only for an old record; retractions are limited a day", async () => {
  const { DB, call, count } = await setup();
  for (const batch of EXAMPLE.batches) await call("POST", BATCHES, batch);
  const gone = (reason) => sealed({ ...EXAMPLE.batches[0], generated_at: "2026-12-27T18:00:01Z", events: [], analyses: [],
    remove: { events: [{ id: "ev_00000000000000000001", reason }], analyses: [] } });
  assert.equal((await call("POST", BATCHES, await gone("expired")))[1].error, "removal_refused");
  DB.raw.exec("INSERT INTO counters (name, used, cap) VALUES ('repair:enrich:2026-12-27', 50, 50)");
  assert.equal((await call("POST", BATCHES, await gone("retracted")))[1].error, "retraction_limit");
  assert.equal(count("events"), 2);
  DB.raw.exec("DELETE FROM counters WHERE name GLOB 'repair:*'");
  assert.equal((await call("POST", BATCHES, await gone("retracted")))[0], 200);
  assert.equal(count("events"), 1);
  for (const table of ["signals", "event_articles", "event_entities"]) {
    const owner = table === "signals" ? "owner_id" : "event_id";
    assert.equal(DB.raw.prepare(`SELECT count(*) AS n FROM ${table} WHERE ${owner} = 'ev_00000000000000000001'`).get().n, 0);
  }
});
