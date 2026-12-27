"""uv run python -m shared.radar status              what the window holds and what waits (reads only)
uv run python -m shared.radar build --out DIR     write the radar.v1 batches a receiver `--target` (default: local) lacks into
                                                  DIR, for reading; nothing is sent and nothing is recorded as delivered
uv run python -m shared.radar translate           the Turkish sentences, when radar.translation.enabled is true

Nothing is scheduled and nothing leaves this machine."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from shared import config, notify, runlog
from shared import db as dbmod
from shared.radar import changes, translate, view

USAGE = "usage: python -m shared.radar status | build --out DIR [--target NAME] | translate"
FIRST_STEP = 22          # the database step that added the radar tables


def _ready() -> None:
    conn = dbmod.connect_readonly()      # reading never upgrades the database
    try:
        if dbmod.version(conn) < FIRST_STEP:
            raise SystemExit("This database has no radar tables yet. Run: uv run python -m shared.db upgrade")
    finally:
        conn.close()


def _plan(target: str):
    _ready()
    reader, plain = view.connect(), dbmod.connect_readonly()
    try:
        current = view.build(reader)
        return current, changes.plan(plain, current, target)
    finally:
        reader.close()
        plain.close()


def status() -> str:
    current, batches = _plan("local")
    states = Counter(item["summary_status"] for item in current.items.values())
    conn = dbmod.connect_readonly()
    try:
        spent = translate.month_spend(conn)
    finally:
        conn.close()
    limit = view.cfg()["translation"]["monthly_max_usd"]
    return notify.message("RADAR · status", [
        f"Window: {current.window['from']} … {current.window['to']} ({current.window['days']} days).",
        f"Posts: {len(current.items)} · Turkish ready {states['ready']}, pending {states['pending']}, failed {states['failed']}, "
        f"no summary {states['none']}.",
        f"Batches a new receiver would get: {len(batches)}.",
        f"Radar AI this month: ${spent:.2f} of ${limit}.",
    ])


def build(out: Path, target: str) -> str:
    out = out.expanduser().resolve()
    if out == config.ROOT or config.ROOT in out.parents:
        raise SystemExit("Choose a folder outside the repository: news records never go into git.")
    _, batches = _plan(target)
    out.mkdir(parents=True, exist_ok=True)
    for n, batch in enumerate(batches, 1):
        (out / f"batch-{n:04d}.json").write_text(json.dumps(batch.doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return notify.message("RADAR · build", [f"{len(batches)} batch(es) written to {out}. Nothing was sent."])


def _translate(run) -> str:
    conn = dbmod.connect()
    try:
        stats = translate.translate_pending(conn, run)
    finally:
        conn.close()
    lines = [f"Translated {stats.translated}, failed {stats.failed}, waiting {stats.waiting}."]
    if stats.note:
        lines.append(stats.note)
    return notify.message("RADAR · translate", lines)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["status"]:
        print(status())
        return 0
    if argv == ["translate"]:
        return runlog.job_main(translate.JOB, _translate)
    if argv[:2] == ["build", "--out"] and len(argv) in (3, 5) and (len(argv) == 3 or argv[3] == "--target"):
        print(build(Path(argv[2]), argv[4] if len(argv) == 5 else "local"))
        return 0
    print(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main())
