// Both versions of the Worker behind a stand-in for Access, for the Python client's end-to-end test. 127.0.0.1 only; D1 is
// Node's SQLite with every migration applied. Test-only routes under /__test are not part of the Worker.
//   node serve.mjs            (RADAR_TEST_NOW, RADAR_TEST_SECRET)

import { createServer } from "node:http";
import { createEntry } from "../../../cloud/radar-ingest/src/enrichment/entry.js";
import { CLIENT, HOST, makeAccess, makeD1, makeEnv } from "../../../cloud/radar-ingest/test/helpers.js";

let time = new Date(process.env.RADAR_TEST_NOW);
const now = () => time;
const access = await makeAccess(now);
const handler = createEntry({ now, loadCerts: access.loadCerts });
let failNext = 0, queries = 0;

const fresh = (upTo) => {
  const d1 = makeD1({ upTo });
  const prepare = d1.prepare;
  // what a free Worker may run in one request: every statement counts
  d1.prepare = (sql) => {
    const count = (statement) => ({
      ...statement,
      bind: (...values) => count(statement.bind(...values)),
      all: () => { queries += 1; return statement.all(); },
      run: () => { queries += 1; return statement.run(); },
      first: () => { queries += 1; return statement.first(); },
      exec: () => { queries += 1; return statement.exec(); },
    });
    return count(prepare(sql));
  };
  return d1;
};
let DB = fresh();
let env = makeEnv(DB);
const seen = { max_queries: 0 };
const all = (sql) => {
  try {
    return DB.raw.prepare(sql).all();
  } catch (error) {
    if (/no such table/.test(error.message)) return [];          // a database without 0002 has no radar.v2 tables
    throw error;
  }
};

const server = createServer(async (request, response) => {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  const raw = Buffer.concat(chunks);
  const send = (status, body, headers = {}) => { response.writeHead(status, headers); response.end(body); };

  if (request.url === "/__test/dump") {
    return send(200, JSON.stringify({
      max_queries: seen.max_queries,
      items: all("SELECT * FROM items ORDER BY id"),
      events: all("SELECT * FROM events ORDER BY id"),
      event_articles: all("SELECT * FROM event_articles ORDER BY 1, 2"),
      event_entities: all("SELECT * FROM event_entities ORDER BY 1, 2, 3, 4"),
      analyses: all("SELECT * FROM analyses ORDER BY article_id"),
      signals: all("SELECT * FROM signals ORDER BY 1, 2, 3, 4, 5"),
      syncs: all("SELECT * FROM enrich_syncs ORDER BY sync_id"),
      counters: all("SELECT * FROM counters ORDER BY name"),
    }));
  }
  if (request.url === "/__test/set") {
    const change = JSON.parse(raw);
    if (change.now) time = new Date(change.now);
    if (change.rebuild) { DB = fresh(change.upTo); env = { ...env, DB }; }
    if (change.env) Object.assign(env, change.env);
    if (change.sql) DB.raw.exec(change.sql);
    if ("size" in change) DB.sizeOverride = change.size;
    if ("fail" in change) failNext = change.fail;          // the n-th batch from now is applied, but its answer is lost
    return send(200, "{}");
  }

  const headers = new Headers();
  for (const [name, value] of Object.entries(request.headers)) headers.set(name, value);
  headers.delete("cf-access-jwt-assertion");
  if (headers.get("cf-access-client-id") !== CLIENT || headers.get("cf-access-client-secret") !== process.env.RADAR_TEST_SECRET) {
    return send(302, "", { location: "/login" });
  }
  headers.set("cf-access-jwt-assertion", await access.token());
  const init = { method: request.method, headers, body: raw.length ? raw : undefined };
  queries = 0;
  const answer = await handler.fetch(new Request(`http://${HOST}${request.url}`, init), env);
  seen.max_queries = Math.max(seen.max_queries, queries);
  if (request.method === "POST" && request.url.endsWith("/batches") && failNext > 0 && --failNext === 0) {
    env = { ...env };
    request.socket.destroy();          // the write happened; the sender never hears it
    return undefined;
  }
  send(answer.status, Buffer.from(await answer.arrayBuffer()), Object.fromEntries(answer.headers));
  return undefined;
});

server.listen(0, HOST, () => console.log(server.address().port));
