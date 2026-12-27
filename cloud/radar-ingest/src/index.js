// radar-ingest: takes the Daily Radar from the Air into D1 (docs/RADAR_SYNC.md). It writes, and tells the sender what it
// holds (ids and hashes). It serves no news.

import { accessVerifier, fetchCerts } from "./access.js";
import { checkBatch, checkCommit, canonical, sha256, ContractError, HEX32, MAX_BYTES, MAX_RECORDS, SYNC_VERSION, VERSION }
  from "./contract.js";
import { AGAIN, alreadyCompleted, applyBatch, arrived, chargedToday, checkTimes, claimSource, commitSync, lastComplete, manifest,
  readState, Refused } from "./store.js";

const REQUIRED = ["DB", "ACCESS_TEAM_DOMAIN", "ACCESS_AUD", "ACCESS_CLIENT_ID", "ALLOWED_HOST"];

function reply(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff" },
  });
}

async function body(request) {
  if (Number(request.headers.get("content-length") || 0) > MAX_BYTES) throw new Refused(413, "too_large");
  const raw = await request.arrayBuffer();
  if (raw.byteLength > MAX_BYTES) throw new Refused(413, "too_large");
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(raw));
  } catch {
    throw new Refused(422, "contract");
  }
}

export function createHandler({ now = () => new Date(), loadCerts = fetchCerts } = {}) {
  const verify = accessVerifier(loadCerts, now);

  async function route(request, env) {
    if (REQUIRED.some((name) => !env[name])) throw new Refused(503, "config");
    const url = new URL(request.url);
    if (url.hostname !== env.ALLOWED_HOST) throw new Refused(404, "not_found");
    if (!(await verify(request.headers.get("cf-access-jwt-assertion"), env))) throw new Refused(401, "unauthorized");

    const settings = {
      windowDays: Number(env.WINDOW_DAYS || 90),
      writeLimit: Number(env.DAILY_WRITE_LIMIT || 25000),
      maxDbBytes: Number(env.MAX_DB_BYTES || 350000000),
    };
    const { meta, size } = await readState(env.DB);
    const time = now();
    const path = `${request.method} ${url.pathname}`;

    if (path === "GET /v1/state") {
      return reply(200, {
        sync_contract: SYNC_VERSION, batch_contract: VERSION, schema_version: Number(meta.schema_version),
        worker_version: env.WORKER_VERSION || "unknown", max_records: MAX_RECORDS, epoch: meta.epoch,
        source_id: meta.source_id || null, watermark: meta.watermark || null, paused: meta.paused !== "0",
        rows_written_today: await chargedToday(env.DB, time), db_bytes: size,
        last_complete: await lastComplete(env.DB),
      });
    }
    if (path === "GET /v1/manifest") {
      const kind = url.searchParams.get("kind");
      if (kind !== "items" && kind !== "days") throw new Refused(404, "not_found");
      return reply(200, await manifest(env.DB, kind, url.searchParams.get("after") || ""));
    }
    if (!["POST /v1/init", "POST /v1/batches", "POST /v1/commit"].includes(path)) throw new Refused(404, "not_found");
    if (meta.paused !== "0") throw new Refused(423, "paused");

    const data = await body(request);
    if (path === "POST /v1/init") {
      if (!HEX32.test(data?.source_id ?? "") || Object.keys(data).length !== 1) throw new Refused(422, "contract");
      await claimSource(env.DB, data.source_id);
      return reply(200, { source_id: data.source_id, epoch: meta.epoch });
    }

    if (!meta.source_id) throw new Refused(409, "not_initialised");
    if (request.headers.get("x-radar-source") !== meta.source_id) throw new Refused(409, "wrong_source");

    if (path === "POST /v1/batches") {
      checkBatch(data);
      const id = (await sha256(canonical([VERSION, data.items, data.days, data.remove]))).slice(0, 32);
      if (id !== data.batch_id) throw new Refused(422, "contract");
      const answer = (done) => reply(200, { accepted: true, batch_id: data.batch_id, ...done });
      if (await arrived(env.DB, data.generated_at, data.batch_id)) return answer(AGAIN(data));
      checkTimes(data.generated_at, data.window, time, settings.windowDays);
      if (data.generated_at < meta.watermark) throw new Refused(409, "stale");
      const repair = request.headers.get("x-radar-repair") === "1";
      return answer(await applyBatch(env.DB, data, { now: time, size, repair, ...settings }));
    }

    checkCommit(data);
    const committed = () => reply(200, { accepted: true, sync_id: data.sync_id, complete: data.complete });
    if (await alreadyCompleted(env.DB, data)) return committed();          // a retry: nothing is written
    checkTimes(data.sync_id, data.window, time, settings.windowDays);
    if (data.sync_id < meta.watermark) throw new Refused(409, "stale");
    await commitSync(env.DB, data, { now: time });
    return committed();
  }

  return {
    async fetch(request, env) {
      try {
        return await route(request, env);
      } catch (error) {
        if (error instanceof Refused) return reply(error.status, { error: error.code });
        if (error instanceof ContractError) return reply(422, { error: "contract" });
        if (String(error?.message).includes("daily row")) return reply(429, { error: "d1_quota" });
        console.error("radar-ingest failed:", error?.name);          // never the request, never its content
        return reply(500, { error: "internal" });
      }
    },
  };
}

export default createHandler();
