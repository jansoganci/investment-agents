import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { canonical, sha256 } from "../src/contract.js";
import { createHandler } from "../src/index.js";
import { HOST, makeAccess, makeD1, makeEnv } from "./helpers.js";

const NOW = new Date("2026-12-27T18:00:00Z");
const SOURCE = "c".repeat(32);
const [full] = JSON.parse(readFileSync(new URL("../../../tests/radar/fixtures/contract_cases.json", import.meta.url), "utf8"));
const ITEM = full.batch.items[0], DAY = full.batch.days[0];
const WINDOW = full.batch.window;

const item = (n, extra = {}) => ({ ...ITEM, id: n.toString(16).padStart(64, "0"), ...extra });
const old = (n) => item(n, { published_at: "2026-09-29T09:00:00Z", day: "2026-09-29" });

async function batch({ items = [], days = [], remove = {}, at = "2026-12-27T18:00:00Z", window = WINDOW } = {}) {
  const gone = { items: remove.items || [], days: remove.days || [] };
  const batch_id = (await sha256(canonical(["radar.v1", items, days, gone]))).slice(0, 32);
  return { contract: "radar.v1", batch_id, generated_at: at, window, items, days, remove: gone };
}

async function setup(extra = {}, { init = true } = {}) {
  let time = NOW;
  const access = await makeAccess(() => time);
  const handler = createHandler({ now: () => time, loadCerts: access.loadCerts });
  const DB = makeD1();
  const env = makeEnv(DB, extra);
  const call = async (method, path, { body, token, headers = {}, host = HOST } = {}) => {
    const all = { "cf-access-jwt-assertion": token ?? (await access.token()), "x-radar-source": SOURCE, ...headers };
    const raw = body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body);
    const response = await handler.fetch(new Request(`https://${host}${path}`, { method, headers: all, body: raw }), env);
    return { status: response.status, body: await response.json() };
  };
  if (init) assert.equal((await call("POST", "/v1/init", { body: { source_id: SOURCE } })).status, 200);
  const send = async (parts, options = {}) => call("POST", "/v1/batches", { body: await batch(parts), ...options });
  const count = (table) => DB.raw.prepare(`SELECT count(*) AS n FROM ${table}`).get().n;
  return { DB, env, access, call, send, count, clock: (at) => { time = new Date(at); } };
}

const code = (answer) => [answer.status, answer.body.error];

test("without a valid token of the one service, nothing answers", async () => {
  const { call, access, clock } = await setup({}, { init: false });
  const other = await makeAccess(() => NOW);
  const bad = {
    none: "", text: "a.b.c", "another key": await other.token(), "another audience": await access.token({ aud: ["x"] }),
    "another issuer": await access.token({ iss: "https://evil.test" }), expired: await access.token({ exp: 1 }),
    "a person, not the service": await access.token({ common_name: undefined, email: "someone@example.test" }),
    "another service": await access.token({ common_name: "other.access" }),
    "no signature algorithm": await access.token({}, { alg: "none" }), "unknown key": await access.token({}, { kid: "k9" }),
  };
  for (const [name, token] of Object.entries(bad)) {
    for (const [method, path] of [["GET", "/v1/state"], ["GET", "/v1/manifest?kind=items"], ["POST", "/v1/batches"], ["GET", "/"]]) {
      const answer = await call(method, path, { token });
      assert.deepEqual(code(answer), [401, "unauthorized"], `${name} ${path}`);
    }
  }
  clock("2027-01-01T00:00:00Z");
  assert.equal((await call("GET", "/v1/state", { token: await access.token() })).status, 200);
  assert.ok(access.loads <= 3, "an unknown key id does not ask for certificates every time");
});

test("a missing setting or another host name refuses everything", async () => {
  for (const name of ["DB", "ACCESS_TEAM_DOMAIN", "ACCESS_AUD", "ACCESS_CLIENT_ID", "ALLOWED_HOST"]) {
    const { call } = await setup({ [name]: "" }, { init: false });
    assert.deepEqual(code(await call("GET", "/v1/state")), [503, "config"], name);
  }
  const { call } = await setup();
  assert.deepEqual(code(await call("GET", "/v1/state", { host: "radar-ingest.someone.workers.dev" })), [404, "not_found"]);
});

test("no route serves news", async () => {
  const { call, send } = await setup();
  await send({ items: [item(1)], days: [DAY] });
  for (const path of ["/", "/v1", "/v1/items", "/v1/days", "/v1/manifest", "/v1/manifest?kind=meta"]) {
    assert.equal((await call("GET", path)).status, 404, path);
  }
  const listed = await call("GET", "/v1/manifest?kind=items");
  assert.equal(JSON.stringify(listed.body).includes("Copper"), false);
  assert.deepEqual(listed.body.rows[0], [item(1).id, await sha256(canonical(item(1))), "2026-12-26"]);
});

test("a batch is stored once; the same one again writes nothing", async () => {
  const { send, count, DB, call } = await setup();
  const first = await send({ items: [item(1), item(2)], days: [DAY] });
  assert.deepEqual([first.status, first.body.written, first.body.unchanged], [200, 3, 0]);
  assert.deepEqual([count("items"), count("days"), count("item_entities")], [2, 1, 4]);
  const before = DB.raw.prepare("SELECT total_changes() AS n").get().n;
  const again = await send({ items: [item(1), item(2)], days: [DAY] });
  assert.deepEqual([again.status, again.body.written, again.body.unchanged], [200, 0, 3]);
  assert.ok(DB.raw.prepare("SELECT total_changes() AS n").get().n - before <= 3);          // the counters only
  assert.equal((await call("GET", "/v1/state")).body.watermark, "2026-12-27T18:00:00Z");
});

test("a changed record replaces its entities", async () => {
  const { send, DB } = await setup();
  await send({ items: [item(1)] });
  await send({ items: [item(1, { entities: [{ type: "region", key: "Chile", label: "Chile", us_listed: null }] })],
    at: "2026-12-27T18:05:00Z" }, {});
  assert.deepEqual(DB.raw.prepare("SELECT type, key, us FROM item_entities").all().map((r) => ({ ...r })),
    [{ type: "region", key: "Chile", us: -1 }]);
});

test("an older sync cannot replace a newer one", async () => {
  const { send, DB } = await setup();
  await send({ items: [item(1, { title: "new" })], at: "2026-12-27T18:00:00Z" });
  assert.deepEqual(code(await send({ items: [item(1, { title: "old" })], at: "2026-12-27T17:00:00Z" })), [409, "stale"]);
  assert.equal(DB.raw.prepare("SELECT title FROM items").get().title, "new");
});

test("a wrong clock, a wrong window, a wrong source or a tampered batch is refused", async () => {
  const { send, call, count } = await setup();
  assert.deepEqual(code(await send({ items: [item(1)], at: "2027-06-01T00:00:00Z" })), [409, "clock"]);
  assert.deepEqual(code(await send({ items: [item(1)], window: { days: 90, from: "2027-03-04", to: "2027-06-01" } })),
    [409, "clock"]);
  assert.deepEqual(code(await send({ items: [item(1)], window: { days: 1, from: "2026-12-27", to: "2026-12-27" } })),
    [409, "window"]);
  assert.deepEqual(code(await send({ items: [item(1)] }, { headers: { "x-radar-source": "d".repeat(32) } })), [409, "wrong_source"]);
  const doc = await batch({ items: [item(1)] });
  doc.items[0] = { ...doc.items[0], title: "changed on the way" };
  assert.deepEqual(code(await call("POST", "/v1/batches", { body: doc })), [422, "contract"]);
  assert.deepEqual(code(await call("POST", "/v1/batches", { body: "{not json" })), [422, "contract"]);
  assert.deepEqual(code(await call("POST", "/v1/batches", { body: "x".repeat(300000) })), [413, "too_large"]);
  assert.equal(count("items"), 0);
});

test("the copy is bound to one database", async () => {
  const fresh = await setup({}, { init: false });
  assert.deepEqual(code(await fresh.send({ items: [item(1)] })), [409, "not_initialised"]);
  const { call } = await setup();
  assert.equal((await call("POST", "/v1/init", { body: { source_id: SOURCE } })).status, 200);
  assert.deepEqual(code(await call("POST", "/v1/init", { body: { source_id: "d".repeat(32) } })), [409, "wrong_source"]);
});

test("only what has grown old is removed", async () => {
  const { send, count } = await setup();
  await send({ items: [item(1), old(2)], days: [DAY] });
  assert.deepEqual(code(await send({ remove: { items: [item(1).id] } })), [409, "removal_refused"]);
  assert.deepEqual(code(await send({ remove: { days: [DAY.day] } })), [409, "removal_refused"]);
  // a sender whose window claims that yesterday is already too old
  const lie = { days: 90, from: "2026-12-27", to: "2027-03-26" };
  assert.deepEqual(code(await send({ remove: { items: [item(1).id] }, window: lie })), [409, "clock"]);
  assert.equal(count("items"), 2);
  // two days later the oldest has left the window
  const later = await setup();
  await later.send({ items: [item(1), old(2)] });
  later.clock("2026-12-29T18:00:00Z");
  const gone = await later.send({ remove: { items: [old(2).id, "f".repeat(64)] }, at: "2026-12-29T18:00:00Z",
    window: { days: 90, from: "2026-10-01", to: "2026-12-29" } });
  assert.deepEqual([gone.status, gone.body.written, later.count("items"), later.count("item_entities")], [200, 1, 1, 2]);
});

test("a repair removes at most one in twenty of what has not grown old", async () => {
  const { send, count } = await setup();
  const all = Array.from({ length: 25 }, (_, n) => item(n + 1));
  await send({ items: all.slice(0, 20) });
  await send({ items: all.slice(20) });
  const repair = { headers: { "x-radar-repair": "1" } };
  assert.deepEqual(code(await send({ remove: { items: [all[0].id, all[1].id] } }, repair)), [409, "removal_refused"]);
  assert.equal((await send({ remove: { items: [all[0].id] } }, repair)).status, 200);
  assert.deepEqual(code(await send({ remove: { items: [all[1].id] } }, repair)), [409, "removal_refused"]);          // same day
  assert.equal(count("items"), 24);
});

test("the daily write limit, a full database, a pause and D1's own limit stop writing", async () => {
  const budget = await setup({ DAILY_WRITE_LIMIT: "20" });
  assert.equal((await budget.send({ items: [item(1)] })).status, 200);
  assert.deepEqual(code(await budget.send({ items: [item(2), item(3)] })), [429, "write_budget"]);
  assert.equal(budget.count("items"), 1);
  budget.clock("2026-12-28T00:00:01Z");          // D1's day is over
  assert.equal((await budget.send({ items: [item(2)], at: "2026-12-28T00:00:00Z" })).status, 200);

  const full = await setup();
  await full.send({ items: [old(1)] });
  full.DB.sizeOverride = 400_000_000;
  assert.deepEqual(code(await full.send({ items: [item(2)] })), [507, "storage_full"]);
  full.clock("2026-12-29T18:00:00Z");
  assert.equal((await full.send({ remove: { items: [old(1).id] }, at: "2026-12-29T18:00:00Z",
    window: { days: 90, from: "2026-10-01", to: "2026-12-29" } })).status, 200);

  const paused = await setup();
  paused.DB.raw.exec("UPDATE meta SET value = '1' WHERE key = 'paused'");
  assert.deepEqual(code(await paused.send({ items: [item(1)] })), [423, "paused"]);
  assert.equal((await paused.call("GET", "/v1/state")).body.paused, true);

  const quota = await setup();
  quota.DB.failOn = "INSERT INTO items";
  quota.DB.failWith = "D1_ERROR: Your account has exceeded D1's free tier daily row write limit.";
  assert.deepEqual(code(await quota.send({ items: [item(1)] })), [429, "d1_quota"]);
});

test("a batch that fails half way leaves nothing", async () => {
  const { DB, send, count } = await setup();
  DB.failOn = "INSERT INTO days";
  const answer = await send({ items: [item(1)], days: [DAY] });
  assert.deepEqual(code(answer), [500, "internal"]);
  assert.equal(JSON.stringify(answer.body).includes("boom"), false);
  assert.deepEqual(["items", "item_entities", "days", "syncs", "sync_batches", "counters"].map(count), [0, 0, 0, 0, 0, 0]);
});

test("a sync is complete only when everything announced arrived", async () => {
  const { send, call, DB } = await setup();
  const at = "2026-12-27T18:00:00Z";
  await send({ items: [item(1)], at });
  const commit = (extra) => call("POST", "/v1/commit", { body: { contract: "radar.sync.v1", sync_id: at, complete: true,
    window: WINDOW, batches: 1, records: 1, health: { sources: [{ source: "emtia", last_scan_at: at, outcome: "complete" }],
      pending_translations: 0 }, ...extra } });
  assert.deepEqual(code(await commit({ records: 2 })), [409, "incomplete"]);
  assert.equal((await call("GET", "/v1/state")).body.last_complete, null);
  assert.equal((await commit({ complete: false, records: 1 })).status, 200);
  assert.equal((await call("GET", "/v1/state")).body.last_complete, null);
  assert.equal((await commit({})).status, 200);
  assert.equal((await call("GET", "/v1/state")).body.last_complete.sync_id, at);
  assert.deepEqual(code(await commit({ note: "x" })), [422, "contract"]);
  // a sync with nothing to send is complete on its own; very old rows are cleared
  DB.raw.exec("INSERT INTO syncs VALUES ('2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', NULL, 0, 0, 'a', 'b', NULL)");
  assert.equal((await commit({ sync_id: "2026-12-27T18:00:01Z", batches: 0, records: 0 })).status, 200);
  assert.deepEqual(DB.raw.prepare("SELECT sync_id FROM syncs ORDER BY 1").all().map((r) => r.sync_id), [at, "2026-12-27T18:00:01Z"]);
});

test("a repair larger than one batch gets its whole allowance", async () => {
  const { send, DB, count } = await setup();
  const insert = DB.raw.prepare(`INSERT INTO items (id, sort_at, window_day, source, url, first_seen_at, text_status,
    summary_status, tags, entities, hash, sync_id)
    VALUES (?, 'a', '2026-12-26', 's', 'u', 'a', 'full', 'none', '[]', '[]', 'h', '')`);
  const ids = Array.from({ length: 600 }, (_, n) => item(n + 1).id);
  for (const id of ids) insert.run(id);
  const repair = { headers: { "x-radar-repair": "1" } };
  assert.equal((await send({ remove: { items: ids.slice(0, 25) } }, repair)).status, 200);
  assert.equal((await send({ remove: { items: ids.slice(25, 30) } }, repair)).status, 200);          // 30 of 600: one in twenty
  assert.deepEqual(code(await send({ remove: { items: ids.slice(30, 31) } }, repair)), [409, "removal_refused"]);
  assert.equal(count("items"), 570);
});

// ---- independent review of PR #77 ----------------------------------------------------------------------------------

const AT = "2026-12-27T18:00:00Z";
const commitBody = (extra = {}) => ({ contract: "radar.sync.v1", sync_id: AT, complete: true, window: WINDOW, batches: 1,
  records: 1, health: { sources: [], pending_translations: 0 }, ...extra });
const statuses = (answers) => answers.map((a) => a.status).sort();

async function probe(extra) {
  const made = await setup(extra);
  made.commit = (parts) => made.call("POST", "/v1/commit", { body: commitBody(parts) });
  made.state = async () => (await made.call("GET", "/v1/state")).body;
  return made;
}

test("a batch sent twice counts once", async () => {
  const { send, commit, state, count } = await probe();
  assert.equal((await send({ items: [item(1)] })).status, 200);
  const again = await send({ items: [item(1)] });
  assert.deepEqual([again.status, again.body.written], [200, 0]);
  assert.deepEqual(code(await commit({ batches: 2, records: 2 })), [409, "incomplete"]);
  assert.equal((await state()).last_complete, null);
  assert.equal((await commit({ batches: 1, records: 1 })).status, 200);
  assert.equal(count("items"), 1);
});

// Two requests at the worst moment: `second` runs whole after `first` has read and before it writes.
async function overlap(DB, first, second) {
  let inner;
  DB.beforeBatch = async () => { inner = await second(); };
  const outer = await first();
  assert.ok(inner, "the second request did not run");
  return [code(outer), code(inner)];
}
const OK = [200, undefined];

test("the same batch arriving twice at once counts once", async () => {
  const { send, commit, state, count, DB } = await probe();
  const one = () => send({ items: [item(1)] });
  assert.deepEqual(await overlap(DB, one, one), [OK, OK]);
  assert.deepEqual(code(await commit({ batches: 2, records: 2 })), [409, "incomplete"]);
  assert.equal((await commit()).status, 200);
  assert.equal(count("items"), 1);
  assert.ok((await state()).rows_written_today <= 11);          // charged once
});

test("a completed sync cannot be changed, and its retries stay harmless", async () => {
  const { send, commit, state, count, DB } = await probe();
  await send({ items: [item(1)] });
  assert.equal((await commit()).status, 200);
  const done = (await state()).last_complete;
  const written = DB.written;
  assert.equal((await commit()).status, 200);                             // the same commit again
  assert.equal((await send({ items: [item(1)] })).status, 200);          // a batch that was part of it, again
  assert.equal(DB.written, written, "a retry writes nothing");
  assert.deepEqual(code(await send({ items: [item(2)] })), [409, "sync_closed"]);
  assert.deepEqual(code(await commit({ complete: false })), [409, "sync_closed"]);
  assert.deepEqual(code(await commit({ batches: 2, records: 2 })), [409, "sync_closed"]);
  assert.deepEqual(code(await commit({ health: { sources: [], pending_translations: 9 } })), [409, "sync_closed"]);
  assert.deepEqual((await state()).last_complete, done);
  assert.equal(count("items"), 1);
  // after a newer sync has arrived, the old one's commit is still answered
  await send({ items: [item(3)], at: "2026-12-27T18:00:05Z" });
  assert.equal((await commit()).status, 200);
});

test("a batch that slips in before a commit makes the commit incomplete", async () => {
  const { send, commit, state, count, DB } = await probe();
  await send({ items: [item(1)] });
  assert.deepEqual(await overlap(DB, () => commit(), () => send({ items: [item(2)] })), [[409, "incomplete"], OK]);
  assert.equal((await state()).last_complete, null);
  assert.equal(count("items"), 2);
});

test("a batch that loses the race with the commit is refused", async () => {
  const { send, commit, count, DB } = await probe();
  await send({ items: [item(1)] });
  assert.deepEqual(await overlap(DB, () => send({ items: [item(2)] }), () => commit()), [[409, "sync_closed"], OK]);
  assert.equal(count("items"), 1);
});

test("a request that read before another spent the budget cannot pass the limit", async () => {
  const { send, state, count, DB } = await probe({ DAILY_WRITE_LIMIT: "20" });
  assert.deepEqual(await overlap(DB, () => send({ items: [item(1)] }), () => send({ items: [item(2)] })),
    [[429, "write_budget"], OK]);
  assert.equal(count("items"), 1);
  assert.ok((await state()).rows_written_today <= 20);
});

test("requests at the same time cannot pass the write limit", async () => {
  const run = async (parallel) => {
    const { send, state, count } = await probe({ DAILY_WRITE_LIMIT: "20" });
    const one = (n) => send({ items: [item(n)] });
    const answers = parallel ? await Promise.all([1, 2, 3, 4, 5].map(one)) : [];
    if (!parallel) for (const n of [1, 2, 3, 4, 5]) answers.push(await one(n));
    return { passed: answers.filter((a) => a.status === 200).length, refused: answers.filter((a) => a.status === 429).length,
      stored: count("items"), charged: (await state()).rows_written_today };
  };
  const together = await run(true), inTurn = await run(false);
  assert.deepEqual(together, inTurn);
  assert.equal(together.passed + together.refused, 5);
  assert.equal(together.stored, together.passed);
  assert.ok(together.charged <= 20, `charged ${together.charged}`);
});

test("a repair cannot pass its daily share by asking twice at once", async () => {
  const { send, count, DB } = await setup();
  const insert = DB.raw.prepare(`INSERT INTO items (id, sort_at, window_day, source, url, first_seen_at, text_status,
    summary_status, tags, entities, hash, sync_id)
    VALUES (?, 'a', '2026-12-26', 's', 'u', 'a', 'full', 'none', '[]', '[]', 'h', '')`);
  const ids = Array.from({ length: 100 }, (_, n) => item(n + 1).id);
  for (const id of ids) insert.run(id);
  const repair = { headers: { "x-radar-repair": "1" } };          // the share of 100 is 5
  const gone = (part) => () => send({ remove: { items: part } }, repair);
  assert.deepEqual(await overlap(DB, gone(ids.slice(0, 3)), gone(ids.slice(3, 6))), [[409, "removal_refused"], OK]);
  assert.equal(count("items"), 97);
});

test("no failure leaves a write that was not counted, or a count without its write", async () => {
  for (const failOn of ["INSERT INTO items", "item_entities", "watermark", "CAST(meta.value", "counters", "sync_batches"]) {
    const { send, state, count, DB } = await probe();
    DB.failOn = failOn;
    const answer = await send({ items: [item(1)] });
    DB.failOn = null;
    const stored = count("items"), charged = (await state()).rows_written_today;
    assert.equal(stored === 0, charged === 0, `${failOn}: ${answer.status}, stored ${stored}, charged ${charged}`);
  }
});

test("an older sync racing with a newer one adds nothing after it", async () => {
  const { send, count, DB } = await setup();
  const older = () => send({ items: [item(1)], at: "2026-12-27T18:00:00Z" });
  const newer = () => send({ items: [item(2)], at: "2026-12-27T18:00:05Z" });
  assert.deepEqual(await overlap(DB, older, newer), [[409, "stale"], OK]);
  assert.equal(count("items"), 1);
});

test("commits racing each other cannot reopen a completed sync", async () => {
  const late = await probe();
  await late.send({ items: [item(1)] });
  assert.deepEqual(await overlap(late.DB, () => late.commit({ complete: false }), () => late.commit()),
    [[409, "sync_closed"], OK]);
  assert.equal((await late.state()).last_complete.sync_id, AT);
  const twins = await probe();
  await twins.send({ items: [item(1)] });
  assert.deepEqual(await overlap(twins.DB, () => twins.commit(), () => twins.commit()), [OK, OK]);
});
