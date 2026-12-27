"""uv run python -m shared.radar status              what the window holds and what waits (reads only)
uv run python -m shared.radar build --out DIR     write the radar.v1 batches a receiver `--target` (default: local) lacks into
                                                  DIR, for reading; nothing is sent and nothing is recorded as delivered
uv run python -m shared.radar translate           the Turkish sentences, when radar.translation.enabled is true
uv run python -m shared.radar sync --target dev|prod [--quiet]
                                                  send what the cloud copy lacks, when radar.sync.enabled is true.
                                                  --quiet (for a schedule) first waits for a running Eye pass
          … --init      bind an empty cloud copy to this database, once
          … --verify    compare the cloud copy with the delivery record (reads only)
          … --repair    make the cloud copy match this database, by hand

Nothing is scheduled. Only `sync` can send anything off this machine, and it is off (docs/RADAR_SYNC.md)."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from shared import config, notify, redact, runlog
from shared import db as dbmod
from shared.radar import changes, lock, sync, translate, view

USAGE = ("usage: python -m shared.radar status | build --out DIR [--target NAME] | translate | "
         "sync --target dev|prod [--quiet | --init | --verify | --repair]")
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


def _sent_lines(report: sync.Report) -> list[str]:
    head = f"{report.sent} record(s) sent, {report.waiting} waiting." + ("" if report.complete else " The sync is not complete.")
    return [head, *report.notes]


def _sync(target: str, mode: str) -> tuple[str, bool]:
    """(message, is it a problem). `--quiet` is for a schedule: a sync with nothing to report prints nothing."""
    conn = dbmod.connect()
    try:
        transport = sync.transport_for(target)
        if mode == "--init":
            return notify.message("RADAR · sync init", [sync.init(conn, transport)]), False
        if mode == "--verify":
            diff = sync.verify(conn, transport, target)
            line = "The two copies match." if diff.none else (
                f"Differences: {diff.missing} missing, {diff.different} different, {diff.extra} extra. "
                "Run sync --repair after checking that this is the right database.")
            return notify.message("RADAR · sync verify", [line]), not diff.none
        if mode == "--repair":
            return notify.message("RADAR · sync repair", _sent_lines(sync.repair(conn, transport, target))), False
        report = sync.sync(conn, transport, target)
        if mode == "--quiet" and not report.notes:
            return "", False
        return notify.message("RADAR · sync", _sent_lines(report)), False
    finally:
        conn.close()


def run_sync(target: str, mode: str) -> int:
    if not sync.settings()["enabled"]:
        if mode != "--quiet":
            print(notify.message("RADAR · sync", ["Off (radar.sync.enabled is false). Nothing was sent."]))
        return 0
    _ready()
    with lock.single_run(sync.LOCK_FILE) as ours:
        if not ours:
            return 0                                  # another sync is running: it will send the same records
        try:
            if mode == "--quiet":
                sync.wait_for_eye()                   # a scheduled run only; by hand it sends at once
            with runlog.run(sync.JOB):
                text, problem = _sync(target, mode)
        except Exception as exc:  # noqa: BLE001 — every error reaches Telegram; a passing outage only the third time
            if mode == "--quiet" and isinstance(exc, sync.Unreachable) and sync.failures_in_a_row() < 3:
                return 0
            print(notify.error(sync.JOB, f"{type(exc).__name__}: {redact.clean(str(exc))}"))
            return 1
    if text:
        print(text)
    return 1 if problem else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["status"]:
        print(status())
        return 0
    if argv == ["translate"]:
        return runlog.job_main(translate.JOB, _translate)
    if (argv[:2] == ["sync", "--target"] and len(argv) in (3, 4) and argv[2] in ("dev", "prod")
            and (len(argv) == 3 or argv[3] in ("--quiet", "--init", "--verify", "--repair"))):
        return run_sync(argv[2], argv[3] if len(argv) == 4 else "")
    if argv[:2] == ["build", "--out"] and len(argv) in (3, 5) and (len(argv) == 3 or argv[3] == "--target"):
        print(build(Path(argv[2]), argv[4] if len(argv) == 5 else "local"))
        return 0
    print(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main())
