"""`radar.v2`: the enrichment projection of the Daily Radar and its synchronization (docs/RADAR_EXPORT_V2.md).

Downstream of the enrichment engine and separate from `radar.v1`: it reads what the engine stored, never changes it, and no
existing module imports it. Not wired into `python -m shared.radar`; nothing is scheduled."""
