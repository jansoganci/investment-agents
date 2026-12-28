// A stand-in for D1 (Node's own SQLite) and for Access (a key made here). No Cloudflare account, no network.

import { readFileSync, readdirSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

const MIGRATIONS = new URL("../migrations/", import.meta.url);
export const TEAM = "team.example.test", AUD = "aud-1", CLIENT = "client-1.access", HOST = "127.0.0.1";

// `upTo` leaves the later migrations out: a database that has not had them yet.
export function makeD1({ upTo } = {}) {
  const db = new DatabaseSync(":memory:");
  for (const name of readdirSync(MIGRATIONS).sort().filter((n) => !upTo || n <= upTo)) {
    db.exec(readFileSync(new URL(name, MIGRATIONS), "utf8"));
  }
  const size = () => db.prepare("PRAGMA page_count").get().page_count * db.prepare("PRAGMA page_size").get().page_size;
  const run = (sql, values) => {
    if (d1.failOn && sql.includes(d1.failOn)) throw new Error(d1.failWith);
    const statement = db.prepare(sql);
    const reads = /^\s*SELECT/i.test(sql);
    const results = reads ? statement.all(...values).map((row) => ({ ...row })) : [];
    const changes = reads ? 0 : statement.run(...values).changes;
    d1.written += Number(changes);
    return { results, meta: { rows_written: Number(changes), size_after: d1.sizeOverride ?? size() } };
  };
  const prepare = (sql, values = []) => ({
    sql,
    bind: (...bound) => prepare(sql, bound),
    all: async () => run(sql, values),
    run: async () => run(sql, values),
    first: async () => run(sql, values).results[0] ?? null,
    exec: () => run(sql, values),
  });
  const d1 = {
    raw: db, written: 0, failOn: null, failWith: "boom", sizeOverride: null,
    prepare: (sql) => prepare(sql),
    // Runs once, between what a request has read and what it writes: the worst moment for another request to arrive.
    beforeBatch: null,
    async batch(statements) {                     // one transaction, as in D1
      const meanwhile = d1.beforeBatch;
      d1.beforeBatch = null;
      if (meanwhile) await meanwhile();
      db.exec("BEGIN");
      try {
        const results = statements.map((statement) => statement.exec());
        db.exec("COMMIT");
        return results;
      } catch (error) {
        db.exec("ROLLBACK");
        throw error;
      }
    },
  };
  return d1;
}

const base64url = (value) => Buffer.from(value).toString("base64url");

export async function makeAccess(now = () => new Date()) {
  const algorithm = { name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" };
  const pair = await crypto.subtle.generateKey(algorithm, true, ["sign", "verify"]);
  const jwk = { ...(await crypto.subtle.exportKey("jwk", pair.publicKey)), kid: "k1" };
  const access = { loads: 0 };
  access.loadCerts = async () => { access.loads += 1; return [jwk]; };
  access.token = async (claims = {}, header = {}) => {
    const seconds = Math.floor(now().getTime() / 1000);
    const head = base64url(JSON.stringify({ alg: "RS256", kid: "k1", ...header }));
    const body = base64url(JSON.stringify({
      iss: `https://${TEAM}`, aud: [AUD], common_name: CLIENT, iat: seconds, exp: seconds + 300, sub: "", ...claims,
    }));
    const signature = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", pair.privateKey, new TextEncoder().encode(`${head}.${body}`));
    return `${head}.${body}.${base64url(new Uint8Array(signature))}`;
  };
  return access;
}

export const makeEnv = (DB, extra = {}) =>
  ({ DB, ACCESS_TEAM_DOMAIN: TEAM, ACCESS_AUD: AUD, ACCESS_CLIENT_ID: CLIENT, ALLOWED_HOST: HOST, ...extra });
