"""Look at what would be exported, from the database of DATA_DIR. Reads only; sends nothing.

    uv run python -m shared.radar.export_v2                  # counts and size
    uv run python -m shared.radar.export_v2 --out FILE       # and the records as JSON"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from shared import clock
from shared import db as dbmod
from shared.radar.export_v2 import source, sync


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m shared.radar.export_v2", description="Preview radar.v2 (no network).")
    parser.add_argument("--out", help="write the records to this JSON file")
    args = parser.parse_args(argv)
    try:
        current = sync.projection(clock.now_utc())
    except (source.SourceError, dbmod.DatabaseMissing) as exc:
        print(exc, file=sys.stderr)
        return 1
    signals = Counter(s["family"] for group in (current.events, current.analyses) for r in group.values() for s in r["signals"])
    records = {"events": list(current.events.values()), "analyses": list(current.analyses.values())}
    size = len(json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    print(f"Window {current.window['from']} … {current.window['to']}")
    print(f"Events {len(current.events)} · analyses {len(current.analyses)} · {size / 1024:.0f} KB")
    print("Signals: " + (", ".join(f"{name} {n}" for name, n in sorted(signals.items())) or "none"))
    print("Health: " + json.dumps(current.health))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump({"window": current.window, **records, "health": current.health}, handle, ensure_ascii=False, indent=1)
        print(f"Written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
