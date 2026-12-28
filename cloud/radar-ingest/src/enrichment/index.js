// The radar.v2 routes (docs/RADAR_EXPORT_V2.md). Like radar.v1's they write and tell the sender what is held (ids and
// hashes); they serve no news. The same guards in the same order: settings, host, Access token, pause, database identity.

import { accessVerifier, fetchCerts } from "../access.js";
import { canonical, sha256, ContractError, MAX_BYTES } from "../contract.js";
import { chargedToday, checkTimes, readState, Refused } from "../store.js";
import { checkBatch, checkCommit, MAX_RECORDS, SCHEMA_VERSION, SYNC_VERSION, VERSION } from "./contract.js";
import { AGAIN, alreadyCompleted, applyBatch, arrived, commitSync, enrichMeta, lastComplete, manifest } from "./store.js";

export const PREFIX = "/v2/enrichment/";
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

export function createEnrichmentHandler({ now = () => new Date(), loadCerts = fetchCerts } = {}) {
  const verify = accessVerifier(loadCerts, now);

  async function route(request, env) {
    if (REQUIRED.some((name) => !env[name])) throw new Refused(503, "config");
    const url = new URL(request.url);
    if (url.hostname !== env.ALLOWED_HOST) throw new Refused(404, "not_found");
    if (!(await verify(request.headers.get("cf-access-jwt-assertion"), env))) throw new Refused(401, "unauthorized");

    const settings = {
      windowDays: Number(env.WINDOW_DAYS || 90),
      writeLimit: Number(env.DAILY_WRITE_LIMIT || 25000),
      enrichWriteLimit: Number(env.ENRICH_DAILY_WRITE_LIMIT || 15000),
      // lower than radar.v1's, so that enrichment fills up before the news does
      maxDbBytes: Number(env.ENRICH_MAX_DB_BYTES || 300000000),
    };
    const path = `${request.method} ${url.pathname.slice(PREFIX.length)}`;
    if (!["GET state", "GET manifest", "POST batches", "POST commit"].includes(path)) throw new Refused(404, "not_found");
    const { meta, size } = await readState(env.DB);
    await enrichMeta(meta);
    const time = now();
    const paused = meta.paused !== "0" || meta.enrich_paused !== "0";

    if (path === "GET state") {
      return reply(200, {
        sync_contract: SYNC_VERSION, batch_contract: VERSION, schema_version: SCHEMA_VERSION,
        max_records: MAX_RECORDS, epoch: meta.enrich_epoch, source_id: meta.source_id || null,
        watermark: meta.enrich_watermark || null, paused, rows_written_today: await chargedToday(env.DB, time),
        db_bytes: size, last_complete: await lastComplete(env.DB),
      });
    }
    if (path === "GET manifest") {
      const kind = url.searchParams.get("kind");
      if (kind !== "events" && kind !== "analyses") throw new Refused(404, "not_found");
      return reply(200, await manifest(env.DB, kind, url.searchParams.get("after") || ""));
    }
    if (paused) throw new Refused(423, "paused");
    const data = await body(request);
    // the database is bound once, by radar.v1's init
    if (!meta.source_id) throw new Refused(409, "not_initialised");
    if (request.headers.get("x-radar-source") !== meta.source_id) throw new Refused(409, "wrong_source");

    if (path === "POST batches") {
      checkBatch(data);
      const id = (await sha256(canonical([VERSION, data.events, data.analyses, data.remove]))).slice(0, 32);
      if (id !== data.batch_id) throw new Refused(422, "contract");
      const answer = (done) => reply(200, { accepted: true, batch_id: data.batch_id, ...done });
      if (await arrived(env.DB, data.generated_at, data.batch_id)) return answer(AGAIN(data));
      checkTimes(data.generated_at, data.window, time, settings.windowDays);
      if (data.generated_at < meta.enrich_watermark) throw new Refused(409, "stale");
      return answer(await applyBatch(env.DB, data, { now: time, size, ...settings }));
    }

    checkCommit(data);
    const committed = () => reply(200, { accepted: true, sync_id: data.sync_id, complete: data.complete });
    if (await alreadyCompleted(env.DB, data)) return committed();          // a retry: nothing is written
    checkTimes(data.sync_id, data.window, time, settings.windowDays);
    if (data.sync_id < meta.enrich_watermark) throw new Refused(409, "stale");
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
        console.error("radar-enrichment failed:", error?.name);          // never the request, never its content
        return reply(500, { error: "internal" });
      }
    },
  };
}
