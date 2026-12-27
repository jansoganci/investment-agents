// Cloudflare Access checks a request before the Worker runs; this checks its signed token again, so that a mistake in the
// Access settings does not open the Worker. Anything missing or unreadable is a refusal.

const CERTS_TTL = 60 * 60 * 1000;
const REFETCH_AFTER = 60 * 1000;          // an unknown key id asks for the certificates again, at most this often

export async function fetchCerts(team) {
  const response = await fetch(`https://${team}/cdn-cgi/access/certs`);
  if (!response.ok) throw new Error("certificates");
  return (await response.json()).keys;
}

function bytes(part) {
  const raw = atob(part.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}

const json = (part) => JSON.parse(new TextDecoder().decode(bytes(part)));

export function accessVerifier(loadCerts, now) {
  let cache = null;

  async function keyFor(team, kid) {
    const time = now().getTime();
    const stale = !cache || cache.team !== team || time - cache.at > CERTS_TTL;
    if (stale || (!cache.keys.some((key) => key.kid === kid) && time - cache.at > REFETCH_AFTER)) {
      cache = { team, at: time, keys: await loadCerts(team) };
    }
    return cache.keys.find((key) => key.kid === kid);
  }

  return async function verify(token, env) {
    try {
      const parts = (token || "").split(".");
      if (parts.length !== 3) return false;
      const header = json(parts[0]);
      const claims = json(parts[1]);
      if (header.alg !== "RS256" || !header.kid) return false;
      const jwk = await keyFor(env.ACCESS_TEAM_DOMAIN, header.kid);
      if (!jwk) return false;
      const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
      const signed = new TextEncoder().encode(`${parts[0]}.${parts[1]}`);
      if (!(await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, bytes(parts[2]), signed))) return false;
      const seconds = now().getTime() / 1000;
      const audience = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
      return claims.iss === `https://${env.ACCESS_TEAM_DOMAIN}`
        && audience.includes(env.ACCESS_AUD)
        && typeof claims.exp === "number" && claims.exp > seconds
        && (claims.nbf === undefined || claims.nbf <= seconds + 60)
        && claims.common_name === env.ACCESS_CLIENT_ID;          // the one service token, not any signed-in person
    } catch {
      return false;
    }
  };
}
