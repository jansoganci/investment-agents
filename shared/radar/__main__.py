"""uv run python -m shared.radar status              what the window holds and what waits (reads only)
uv run python -m shared.radar find SEARCH [SEARCH ...] [--from DAY] [--to DAY] [--tag NAME] [--company NAME]
                                  [--limit N | --all] [--json]
                                                  the stored posts that match, best first (20 unless told otherwise); reads
                                                  only, no model is asked. "bakir* AND (arz* OR uretim*)" (docs/RADAR_SEARCH.md)
uv run python -m shared.radar build --out DIR     write the radar.v1 batches a receiver `--target` (default: local) lacks into
                                                  DIR, for reading; nothing is sent and nothing is recorded as delivered
uv run python -m shared.radar translate           the Turkish sentences, when radar.translation.enabled is true
uv run python -m shared.radar enrich [--dry] [--ids FILE] [--limit N] [--max-calls N]
                                                  extract claims and events from new articles, when radar.enrich is on.
                                                  --dry says what would be sent and its worst case (reads only)
uv run python -m shared.radar enrich-report [--days N | --article ID | --event ID]
uv run python -m shared.radar enrich-replay       today's checks and event rules over the stored answers, in memory:
                                                  no model is asked and nothing is written
uv run python -m shared.radar enrich-eval --labels FILE
                                                  stored claims against my labels; no model is asked
uv run python -m shared.radar codex-check         is the installed Codex CLI still isolated? Uses a local stand-in, no model
uv run python -m shared.radar sync --target dev|prod [--quiet]
                                                  send what the cloud copy lacks, when radar.sync.enabled is true.
                                                  --quiet (for a schedule) first waits for a running Eye pass
          … --init      bind an empty cloud copy to this database, once
          … --verify    compare the cloud copy with the delivery record (reads only)
          … --repair    make the cloud copy match this database, by hand
uv run python -m shared.radar enrich-sync --target dev|prod
                                                  radar.sync, then radar.v2 (what the enrichment found) if that sync completed,
                                                  when radar.sync.enabled and radar.enrich_sync.enabled are true
          … --verify    compare the cloud's radar.v2 copy with its delivery record (reads only)
          … --repair    radar.sync, then make the cloud's radar.v2 copy match this database, by hand

An ordinary `sync` goes on with radar.v2 by itself only when radar.enrich_sync.after_sync is true too (it is not).

Nothing is scheduled. Only `sync` and `enrich-sync` can send anything off this machine, and both are off (docs/RADAR_SYNC.md,
docs/RADAR_EXPORT_V2.md). The enrichment sends article text to the model of its executor and publishes nothing
(docs/RADAR_ENRICHMENT.md)."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from shared import ai, clock, config, notify, redact, runlog
from shared import db as dbmod
from shared.radar import budget, changes, codex_check, enrich, evaluate, extract, find, lock, mappings, replay, report, sync, translate, view
from shared.radar import executor as executors
from shared.radar.export_v2 import sync as enrich_sync

USAGE = ("usage: python -m shared.radar status | "
         "find SEARCH [SEARCH ...] [--from DAY] [--to DAY] [--tag NAME] [--company NAME] [--limit N | --all] [--json] | "
         "build --out DIR [--target NAME] | translate | "
         "enrich [--dry] [--ids FILE] [--limit N] [--max-calls N] | "
         "enrich-report [--days N | --article ID | --event ID | --review [--all]] | "
         "enrich-map --kind KIND --name NAME (--same KEY | --new | --ignore | --reset) [--note TEXT] | "
         "enrich-replay | enrich-eval --labels FILE | codex-check | sync --target dev|prod [--quiet | --init | --verify | --repair] | "
         "enrich-sync --target dev|prod [--verify | --repair]")
FIRST_STEP = 22          # the database step that added the radar tables
FIND_LIMIT = 20          # posts `find` shows unless told otherwise
ENRICH_STEP = 24         # … and the enrichment tables, with the queue: what reading them needs
WRITE_STEP = 27          # what writing extract.v4 claims needs
MAP_STEP = 25            # … and keeping a decision about a name


def _ready(step: int = FIRST_STEP) -> None:
    conn = dbmod.connect_readonly()      # reading never upgrades the database
    try:
        if dbmod.version(conn) < step:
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
    limit = view.cfg()["ai"]["monthly_max_usd"]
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


def _find(argv: list[str]) -> int | None:
    count = next((n for n, word in enumerate(argv) if word.startswith("--")), len(argv))
    flags = _flags(argv[count:], {"--from": True, "--to": True, "--tag": True, "--company": True, "--limit": True, "--all": False,
                                  "--json": False})
    if not count or flags is None or ("--limit" in flags and ("--all" in flags or not flags["--limit"].isdecimal())):
        return None
    _ready()
    limit = None if "--all" in flags else int(flags.get("--limit", FIND_LIMIT))
    try:
        found = find.open_archive().find(argv[:count], since=flags.get("--from"), until=flags.get("--to"), tag=flags.get("--tag"),
                                         company=flags.get("--company"), limit=limit)
    except find.BadSearch as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False) if "--json" in flags
              else notify.message("RADAR · find", [f"Not searched: {error}."]))
        return 2
    print(find.as_json(found) if "--json" in flags else notify.message("RADAR · find", find.lines(found), cut=False))
    return 0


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


def _enrich_lines(stats: enrich.Stats) -> list[str]:
    lines = [f"Articles answered {stats.ok}, failed {stats.failed}, without text {stats.cut}, waiting {stats.waiting}. "
             f"Claims {stats.claims}, rejected {stats.rejected}."]
    if stats.deferred:
        lines.append(f"Given back without a try used: {stats.deferred} (infrastructure or a batch with nothing usable).")
    links = stats.links
    if links:
        lines.append(f"Events: {links.new} new, {links.joined} joined, {links.supported} supporting statement(s), {links.asked} "
                     f"linking question(s), {links.waiting} claim(s) waiting.")
    return lines + [note for note in (stats.note, links.note if links else "") if note]


def _dry(ids: list[int] | None, limit: int | None, max_calls: int | None = None) -> str:
    """What a run would send now. Reads only; no model is asked."""
    _ready(ENRICH_STEP)
    radar = view.cfg()
    settings = radar["enrich"]
    executor = executors.chosen(settings)
    conn = dbmod.connect_readonly()
    try:
        todo = enrich.pending(conn, settings, clock.now_utc(), ids)
        taken = [item for item in todo if not item["missing"]]
        taken = taken[: min(limit if limit is not None else settings["per_run_max"], settings["per_run_max"])]
        groups = enrich.batches(taken, max(1, settings["batch_size"]), settings["batch_max_chars"])
        try:
            paid = executors.ApiExecutor()
            most = sum(paid.worst_case(extract.SYSTEM, extract.payload([i["post"] for i in group]), settings["max_tokens"], conn)
                       for group in groups)
            cost = f"On the paid API: ${most:.2f} at most (event linking not included)."
        except (ai.AIError, budget.CostUnknown) as error:
            cost = f"No worst case for the paid API: {error}"
        spent = budget.month_spend(conn)
        paused = conn.execute("SELECT resume_at FROM radar_ai_pauses WHERE executor = ? AND resume_at > ? ORDER BY id DESC LIMIT 1",
                              (executor.name if executor else "", clock.utc_iso())).fetchone()
        cap = settings["max_calls_per_run"] if max_calls is None else min(max_calls, settings["max_calls_per_run"])
    finally:
        conn.close()
    ready = enrich.off_reason({**settings, "enabled": True}, executor)
    return notify.message("RADAR · enrich (dry run)", [
        f"Enabled: {settings['enabled']} · executor: {settings['executor']} · since: {settings['since']}.",
        f"Waiting: {len(todo)} article(s); this run would ask about {len(taken)} in {len(groups)} batch(es).",
        f"Model calls: at most {cap}, extraction and event linking together.",
        cost if settings["executor"] != "codex" else "On the subscription: no charge per call; its quota is used.",
        f"Executor: {ready or 'ready'}" + (f" Paused until {paused[0]}." if paused else ""),
        f"Radar AI this month: ${spent:.2f} of ${radar['ai']['monthly_max_usd']}. Nothing was sent.",
    ])


def _enrich(ids: list[int] | None, limit: int | None, max_calls: int | None = None) -> int:
    settings = view.cfg()["enrich"]
    executor = executors.chosen(settings)
    off = enrich.off_reason(settings, executor)
    if off:
        print(notify.message("RADAR · enrich", [off]))
        return 0
    _ready(WRITE_STEP)

    def work(run) -> str:
        conn = dbmod.connect()
        try:
            stats = enrich.enrich_pending(conn, run, executor=executor, ids=ids, limit=limit, max_calls=max_calls)
        finally:
            conn.close()
        return notify.message("RADAR · enrich", _enrich_lines(stats))
    return runlog.job_main(enrich.JOB, work)


def _read(make) -> int:
    """Print what `make(conn)` gives, from a connection that cannot write."""
    _ready(ENRICH_STEP)
    conn = dbmod.connect_readonly()
    try:
        print("\n".join(make(conn)))
    finally:
        conn.close()
    return 0


def _flags(argv: list[str], known: dict[str, bool]) -> dict | None:
    """{flag: value} (True for a flag without one), or None when the arguments are not understood."""
    out: dict = {}
    rest = list(argv)
    while rest:
        flag = rest.pop(0)
        if flag not in known or flag in out or (known[flag] and not rest):
            return None
        out[flag] = rest.pop(0) if known[flag] else True
    return out


def _map(flags: dict) -> int:
    """Keep one decision of mine about an entity name. No model; a new row, never a change to an old one."""
    chosen = [name for name in ("--same", "--new", "--ignore", "--reset") if name in flags]
    if "--kind" not in flags or "--name" not in flags or len(chosen) != 1:
        raise ValueError("enrich-map needs --kind, --name and one of --same KEY, --new, --ignore, --reset")
    _ready(MAP_STEP)
    conn = dbmod.connect()
    try:
        mappings.record(conn, flags["--kind"], flags["--name"], chosen[0][2:], flags.get("--same"), flags.get("--note"))
    finally:
        conn.close()
    print(notify.message("RADAR · enrich-map", [f"Kept: {flags['--kind']} \"{flags['--name']}\" → {chosen[0][2:]}. It applies "
                                               "to stored claims when they are read; events already made are not changed."]))
    return 0


def _evaluation(conn, labels: dict) -> list[str]:
    values = evaluate.measure(conn, labels)
    return (evaluate.lines(values) + evaluate.to_judge(conn, labels)
            + evaluate.compare_rules(conn, labels, view.cfg()["enrich"]) + evaluate.consumption(conn, labels, values))


def _enrich_command(argv: list[str]) -> int | None:
    command, rest = argv[0], argv[1:]
    if command == "codex-check":
        if rest:
            return None
        passed, lines = codex_check.check(view.cfg()["enrich"]["codex"])
        print(notify.message("RADAR · codex-check", lines, cut=False))
        return 0 if passed else 1
    try:
        if command == "enrich":
            flags = _flags(rest, {"--dry": False, "--limit": True, "--ids": True, "--max-calls": True})
            if flags is None:
                return None
            limit = int(flags["--limit"]) if "--limit" in flags else None
            max_calls = int(flags["--max-calls"]) if "--max-calls" in flags else None
            if min(limit or 0, max_calls or 0) < 0:
                return None
            ids = ([int(n) for n in Path(flags["--ids"]).read_text(encoding="utf-8").split()]
                   if "--ids" in flags else None)
            if "--dry" in flags:
                print(_dry(ids, limit, max_calls))
                return 0
            return _enrich(ids, limit, max_calls)
        if command == "enrich-report":
            flags = _flags(rest, {"--days": True, "--article": True, "--event": True, "--review": False, "--all": False})
            if flags is None or len([f for f in flags if f != "--all"]) > 1 or ("--all" in flags and "--review" not in flags):
                return None
            if "--review" in flags:
                return _read(lambda conn: report.review(conn, "--all" in flags))
            if "--article" in flags:
                number = int(flags["--article"])
                return _read(lambda conn: report.article(conn, number))
            if "--event" in flags:
                return _read(lambda conn: report.event(conn, flags["--event"]))
            days = int(flags.get("--days", 7))
            return _read(lambda conn: report.period(conn, days))
        if command == "enrich-map":
            flags = _flags(rest, {"--kind": True, "--name": True, "--same": True, "--new": False, "--ignore": False,
                                  "--reset": False, "--note": True})
            if flags is None:
                return None
            return _map(flags)
        if command == "enrich-replay" and not rest:
            return _read(lambda conn: replay.run(conn, view.cfg()["enrich"]))
        if command == "enrich-eval" and len(rest) == 2 and rest[0] == "--labels":
            labels = json.loads(Path(rest[1]).read_text(encoding="utf-8"))
            return _read(lambda conn: _evaluation(conn, labels))
    except ValueError:
        return None
    return None


def _sent_lines(report: sync.Report) -> list[str]:
    head = f"{report.sent} record(s) sent, {report.waiting} waiting." + ("" if report.complete else " The sync is not complete.")
    return [head, *report.notes]


def _verify_lines(diff: sync.Difference, repair: str) -> list[str]:
    if diff.none:
        return ["The two copies match."]
    return [f"Differences: {diff.missing} missing, {diff.different} different, {diff.extra} extra. "
            f"Run {repair} after checking that this is the right database."]


def _sync(target: str, mode: str) -> tuple[str, bool, bool]:
    """(message, is it a problem, did an ordinary sync complete). `--quiet` is for a schedule: a sync with nothing to report
    prints nothing."""
    conn = dbmod.connect()
    try:
        transport = sync.transport_for(target)
        if mode == "--init":
            return notify.message("RADAR · sync init", [sync.init(conn, transport)]), False, False
        if mode == "--verify":
            diff = sync.verify(conn, transport, target)
            return notify.message("RADAR · sync verify", _verify_lines(diff, "sync --repair")), not diff.none, False
        if mode == "--repair":
            return notify.message("RADAR · sync repair", _sent_lines(sync.repair(conn, transport, target))), False, False
        report = sync.sync(conn, transport, target)
        if mode == "--quiet" and not report.notes:
            return "", False, report.complete
        return notify.message("RADAR · sync", _sent_lines(report)), False, report.complete
    finally:
        conn.close()


def _enrich_sync(target: str, mode: str) -> tuple[str, bool]:
    """(message, is it a problem) for radar.v2. The caller has seen the radar.v1 sync complete, except for --verify."""
    conn = dbmod.connect()
    try:
        transport = sync.transport_for(target)
        if mode == "--verify":
            diff = enrich_sync.verify(conn, transport, target)
            return notify.message("RADAR · enrich sync verify", _verify_lines(diff, "enrich-sync --repair")), not diff.none
        repair = mode == "--repair"
        report = (enrich_sync.repair if repair else enrich_sync.sync)(conn, transport, target)
        if mode == "--quiet" and not report.notes:
            return "", False
        return notify.message("RADAR · enrich sync repair" if repair else "RADAR · enrich sync", _sent_lines(report)), False
    finally:
        conn.close()


def _job(job: str, mode: str, work, before=None) -> tuple[int, object]:
    """Run `work` as one `runs` row of `job`, after `before`. (exit code, its result or None). Every error reaches Telegram;
    on a schedule a passing outage only the third time in a row."""
    try:
        if before:
            before()
        with runlog.run(job):
            return 0, work()
    except Exception as exc:  # noqa: BLE001
        if mode == "--quiet" and isinstance(exc, sync.Unreachable) and sync.failures_in_a_row(job) < 3:
            return 0, None
        print(notify.error(job, f"{type(exc).__name__}: {redact.clean(str(exc))}"))
        return 1, None


def _run_news(target: str, mode: str) -> tuple[int, bool]:
    """The radar.v1 command. (exit code, did an ordinary sync complete)."""
    wait = sync.wait_for_eye if mode == "--quiet" else None          # a scheduled run only; by hand it sends at once
    code, result = _job(sync.JOB, mode, lambda: _sync(target, mode), wait)
    if result is None:
        return code, False
    text, problem, complete = result
    if text:
        print(text)
    return (1 if problem else 0), complete


def _run_enrichment(target: str, mode: str) -> int:
    """The radar.v2 command, its own job: whatever happens here leaves the radar.v1 run as it was."""
    code, result = _job(enrich_sync.JOB, mode, lambda: _enrich_sync(target, mode))
    if result is None:
        return code
    text, problem = result
    if text:
        print(text)
    return 1 if problem else 0


def run_sync(target: str, mode: str) -> int:
    if not sync.settings()["enabled"]:
        if mode != "--quiet":
            print(notify.message("RADAR · sync", ["Off (radar.sync.enabled is false). Nothing was sent."]))
        return 0
    _ready()
    with lock.single_run(sync.LOCK_FILE) as ours:
        if not ours:
            return 0                                  # another sync is running: it will send the same records
        code, complete = _run_news(target, mode)
        v2 = enrich_sync.settings()
        if code or mode not in ("", "--quiet") or not (v2["enabled"] and v2["after_sync"]):
            return code
        if complete:
            return _run_enrichment(target, mode)
        if not mode:
            print(notify.message("RADAR · enrich sync", ["Not started: radar.v1 is not complete."]))
    return code


def run_enrich_sync(target: str, mode: str) -> int:
    """By hand. Sending and repairing run an ordinary radar.v1 sync first and go on only if it completed."""
    if not sync.settings()["enabled"] or not enrich_sync.settings()["enabled"]:
        print(notify.message("RADAR · enrich sync", [
            "Off (radar.sync.enabled and radar.enrich_sync.enabled must both be true). Nothing was sent."]))
        return 0
    _ready()
    with lock.single_run(sync.LOCK_FILE) as ours:
        if not ours:
            print(notify.message("RADAR · enrich sync", ["Another sync is running; nothing was done."]))
            return 0
        if mode != "--verify":                        # --verify only reads
            code, complete = _run_news(target, "")
            if not complete:
                print(notify.message("RADAR · enrich sync", ["Not started: radar.v1 is not complete."]))
                return code
        return _run_enrichment(target, mode)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["status"]:
        print(status())
        return 0
    if argv[:1] == ["find"]:
        code = _find(argv[1:])
        if code is not None:
            return code
    if argv == ["translate"]:
        return runlog.job_main(translate.JOB, _translate)
    if (argv[:2] == ["enrich-sync", "--target"] and len(argv) in (3, 4) and argv[2] in ("dev", "prod")
            and (len(argv) == 3 or argv[3] in ("--verify", "--repair"))):
        return run_enrich_sync(argv[2], argv[3] if len(argv) == 4 else "")
    if argv and (argv[0].startswith("enrich") or argv[0] == "codex-check"):
        code = _enrich_command(argv)
        if code is not None:
            return code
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
