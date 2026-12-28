// The Worker with both versions: /v2/enrichment/* here, everything else by radar.v1's handler, unchanged. Not the deployed
// entry point yet; integration points `main` in wrangler.jsonc at this file (docs/RADAR_EXPORT_V2.md).

import { createHandler } from "../index.js";
import { createEnrichmentHandler, PREFIX } from "./index.js";

export function createEntry(options) {
  const v1 = createHandler(options), v2 = createEnrichmentHandler(options);
  return {
    fetch(request, env) {
      return new URL(request.url).pathname.startsWith(PREFIX) ? v2.fetch(request, env) : v1.fetch(request, env);
    },
  };
}

export default createEntry();
