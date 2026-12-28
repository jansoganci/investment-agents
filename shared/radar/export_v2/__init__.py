"""`radar.v2`: the enrichment projection of the Daily Radar and its synchronization (docs/RADAR_EXPORT_V2.md).

Downstream of the enrichment engine and separate from `radar.v1`: it reads what the engine stored and never changes it. Only
`python -m shared.radar` imports it; sending is off unless `radar.enrich_sync` says otherwise, and nothing is scheduled."""
