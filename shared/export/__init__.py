"""The weekly export for Decision Desk (docs/EXPORT_PLAN.md). Reads the Counter's results from SQLite (read-only, only the columns in
`allowlist.READS`) and writes one JSON file per ISO week, plus `index.json` and `latest.json`, into Drive `Investing/Export/candidates/`.

    uv run python -m shared.export --sunday | --final | --week 2026-W49 [--dry] | --backfill [--dry]
"""
