// The Worker behind a stand-in for Access, for the Python client's end-to-end test. Listens on 127.0.0.1 only.
//   node serve.js            (RADAR_TEST_NOW, RADAR_TEST_SECRET)
// Test-only routes under /__test are not part of the Worker.

import { createServer } from "node:http";
import { createHandler } from "../src/index.js";
import { CLIENT, HOST, makeAccess, makeD1, makeEnv } from "./helpers.js";

let time = new Date(process.env.RADAR_TEST_NOW);
const now = () => time;
const access = await makeAccess(now);
const handler = createHandler({ now, loadCerts: access.loadCerts });
let DB = makeD1();
let env = makeEnv(DB);
const seen = { login: 0 };

const server = createServer(async (request, response) => {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  const raw = Buffer.concat(chunks);
  const send = (status, body, headers = {}) => { response.writeHead(status, headers); response.end(body); };

  if (request.url === "/login") { seen.login += 1; return send(200, "sign in"); }
  if (request.url === "/__test/dump") {
    return send(200, JSON.stringify({
      login: seen.login,
      items: DB.raw.prepare("SELECT * FROM items ORDER BY sort_at DESC, id DESC").all(),
      days: DB.raw.prepare("SELECT * FROM days ORDER BY day").all(),
      entities: DB.raw.prepare("SELECT * FROM item_entities ORDER BY 1, 2, 3, 4, 5").all(),
      syncs: DB.raw.prepare("SELECT * FROM syncs ORDER BY sync_id").all(),
    }));
  }
  if (request.url === "/__test/set") {
    const change = JSON.parse(raw);
    if (change.now) time = new Date(change.now);
    if (change.rebuild) { DB = makeD1(); env = makeEnv(DB, env); env.DB = DB; }
    if (change.env) Object.assign(env, change.env);
    if (change.sql) DB.raw.exec(change.sql);
    if ("size" in change) DB.sizeOverride = change.size;
    return send(200, "{}");
  }

  const headers = new Headers();
  for (const [name, value] of Object.entries(request.headers)) headers.set(name, value);
  headers.delete("cf-access-jwt-assertion");                 // only "Access" may set it
  if (headers.get("cf-access-client-id") !== CLIENT || headers.get("cf-access-client-secret") !== process.env.RADAR_TEST_SECRET) {
    return send(302, "", { location: "/login" });            // what Access does without its strict setting
  }
  headers.set("cf-access-jwt-assertion", await access.token());
  const init = { method: request.method, headers, body: raw.length ? raw : undefined };
  const answer = await handler.fetch(new Request(`http://${HOST}${request.url}`, init), env);
  send(answer.status, Buffer.from(await answer.arrayBuffer()), Object.fromEntries(answer.headers));
});

server.listen(0, HOST, () => console.log(server.address().port));
