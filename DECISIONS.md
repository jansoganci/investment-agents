# Decisions

## 2026-12-16 | Verify financial data before UI work

A split can make plausible per-share growth wrong. Verify source periods, diluted share units and calculations first. Validate the presentation of those numbers next. Frontend design waits for both steps. Preserve scoring and the existing valuation rules.

## 2026-12-16 | Company comparison

Select metrics with the owner one at a time before changing calculations or the export. Build the backend after selection, then have Claude Code design the UI in Decision Desk. This avoids implementing fields just because they appeared in a mockup.

[Decision Desk's decision log](https://github.com/jansoganci/decision-desk/blob/main/DECISIONS.md) owns the eight approved categories and individual display choices. Record local computation and export decisions here when approved. Display approval alone does not change scoring or permit private data in exports.

Earlier analysis rules remain in the [roadmap](docs/YOL_HARITASI_v2.md).
