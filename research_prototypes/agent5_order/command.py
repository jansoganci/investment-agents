"""Would another order of the same candidates bring more related posts into the first 100? (docs/AGENT5_ORDER.md, package 2 of
docs/agent-5-roadmap.md)

    python -m research_prototypes.agent5_order --db COPY --record FILE --practice-dir DIR --out NEW_DIR

The inputs, what is refused and what may be written are those of the offline replay (research_prototypes/agent5_replay), which runs first and
must pass. No model is asked. Ends with 0 an order passes, 1 none does, 2 refused or wrong usage, 3 NOT MEASURABLE."""

from __future__ import annotations

import hashlib
import json
import sys
from time import perf_counter

from research_prototypes.agent5_order import orders
from research_prototypes.agent5_replay import command as package1
from research_prototypes.agent5_replay import inputs, replay

USAGE = "usage: python -m research_prototypes.agent5_order --db COPY --record FILE --practice-dir DIR --out NEW_DIR"


def _lists(db, record: inputs.Record, limit: int):
    """(archive, the posts of every search, the day of every post, the replay): on an index built anew, held against the record again."""
    archive = inputs.open_copy(db)
    lists, days = replay.search(archive, record)
    again = replay.Replay(lists, replay.in_order_met(lists), replay.in_turn(lists, limit))
    replay.compare(record, again, days)
    return archive, lists, days, again


def _ordered(db, record: inputs.Record, limit: int) -> tuple[dict, dict, dict]:
    """(the four orders, every candidate with its searches, seconds for each)"""
    started = perf_counter()
    archive, lists, days, again = _lists(db, record, limit)
    seconds, out = {"open_and_search": perf_counter() - started}, {}
    for method in orders.METHODS:
        started = perf_counter()
        out[method] = orders.order(method, lists, days, archive, record)
        seconds[method] = perf_counter() - started
        orders.same_posts(method, out[method], again.met)
    return out, again.met, seconds


def work(db, record_file, practice) -> dict:
    """The whole report. `results` holds everything that must be the same in every run; `runtime_seconds` stands apart from it."""
    started = perf_counter()
    before = package1._work(db, record_file, practice)
    done = {"question": inputs.QUESTION, "verdict": "NOT MEASURABLE", "reason": None, "package_1": before["verdict"], "replay": before["replay"],
            "labels": None, "results": None, "recommended": None, "results_sha256": None, "reproduced": None, "runtime_seconds": None,
            "inputs_sha256": before["inputs_sha256"], "sqlite": before["sqlite"]}
    if before["verdict"] != "PASS":
        return {**done, "reason": f"package 1 did not pass: {before['reason']}"}
    try:
        record, marks, limit = inputs.record(record_file), inputs.marks(practice), before["replay"]["limit"]
        found, met, seconds = _ordered(db, record, limit)
        again = _ordered(db, record, limit)
        if (found, met) != again[:2]:
            raise inputs.NotMeasurable("a second run on a new index gave another order")
        results = orders.measure(found, met, marks, limit)
    except replay.Different:
        return {**done, "reason": "the searches did not give the recorded posts a second time"}
    except inputs.NotMeasurable as error:
        return {**done, "reason": str(error)}
    files = {"db": db, "record": record_file, **inputs.mark_files(practice)}
    if {name: inputs.fingerprint(path) for name, path in files.items()} != before["inputs_sha256"]:
        return {**done, "reason": "an input changed while it was read"}
    best = orders.recommended(results)
    return {**done, "verdict": "PASS" if best else "FAIL", "reason": None if best else "no order reaches the target without losing a post it must keep",
            "labels": {"status": "PROVISIONAL" if marks.owner_open else "FINAL", "marked": len(marks.related), "owner_answers_open": marks.owner_open},
            "results": results, "recommended": best or orders.BASE,
            "results_sha256": hashlib.sha256(json.dumps(results, sort_keys=True).encode()).hexdigest(), "reproduced": True,
            "runtime_seconds": {**{k: round(v, 6) for k, v in seconds.items()}, "all": round(perf_counter() - started, 3)}}


def _ids(posts: list[int]) -> str:
    return " ".join(map(str, posts)) or "none"


def text(done: dict) -> str:
    """The short report: numbers, post ids and fixed words only."""
    out = [f"AGENT 5 · order of the candidates, {inputs.QUESTION}: {done['verdict']}"]
    if done["reason"]:
        out.append(f"Reason: {done['reason']}.")
    if done["replay"]["result"] == "FAIL":
        out.append("First difference: " + ", ".join(f"{k} {v}" for k, v in done["replay"]["first_difference"].items()) + ".")
    r = done["results"]
    if r is None:
        return "\n".join([*out, "No order was compared."]) + "\n"
    c, labels, lost, base = r["candidates"], done["labels"], r["base_losses"], orders.BASE
    out += [f"Labels: {labels['status']}, {labels['marked']} posts marked, {labels['owner_answers_open']} answers of the owner open.",
            f"The same {c['posts']} candidates in every order: {c['related']} related, {c['unrelated']} unrelated, {c['unknown']} unknown (no mark).",
            f"Today's order leaves {lost['posts']} related outside the first {r['limit']}: {lost['found_by_several']} found by several searches, "
            f"{lost['found_by_one']} by one.", ""]
    for method, m in r["methods"].items():
        f, s, t, back = m["first"], m["single_search"], m["target"], m["losses_of_base"]
        out += [f"{method} · {m['name']}: {m['verdict']}",
                f"  first {r['limit']}: {m['recall']['found']} of {m['recall']['of']} related ({m['recall']['percent']}%, needed {t['needed']}), "
                f"{f['unrelated']} unrelated, {f['unknown']} unknown",
                "  related in the first " + ", ".join(f"{d}: {at['found']}" for d, at in m["recall_at"].items()) + " (described only)",
                f"  old search: found {m['found_by_old_search']['in_first']} of {m['found_by_old_search']['posts']}, "
                f"missed {m['missed_by_old_search']['in_first']} of {m['missed_by_old_search']['posts']}"]
        if method != base:
            out += [f"  against {base}: related gained {_ids(m['related_gained'])}; lost {_ids(m['related_lost'])}; {m['unknown_gained']} unknown came in",
                    f"  of today's {back['posts']} losses back: {len(back['recovered'])}; still outside: {_ids(back['still_outside'])}",
                    f"  found by one search only: {s['kept']} of {s['in_base']} kept; lost {_ids(s['lost'])}"]
    time = done["runtime_seconds"]
    passed = done["verdict"] == "PASS"
    out += ["", f"Recommended: {done['recommended']}. " + ("A recommendation only: nothing was changed." if passed else
            "Today's order stays. The condition of package 7 is met; it was not started."),
            f"Twice the same, the second time on a new index. Results {done['results_sha256']}",
            "Seconds: " + ", ".join(f"{name} {value}" for name, value in time.items())]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    given = package1._arguments(sys.argv[1:] if argv is None else argv)
    if given is None:
        print(USAGE)
        return 2
    try:
        db = inputs.database(given["--db"])
        record_file = inputs.input_file(given["--record"], "--record")
        practice = inputs.input_folder(given["--practice-dir"], "--practice-dir")
        out = inputs.new_folder(given["--out"], practice)
    except inputs.Refused as error:
        print(f"Refused: {error}. Nothing was written.")
        return 2
    try:
        done = work(db, record_file, practice)
        files = {"report.json": json.dumps(done, ensure_ascii=False, indent=1) + "\n", "report.txt": text(done)}
        out.mkdir()                                  # fails if it appeared in the meantime
        for name, content in files.items():
            with (out / name).open("x", encoding="utf-8") as file:
                file.write(content)
    except Exception as error:  # noqa: BLE001 — an unforeseen message or traceback could repeat a post or a search
        print(f"Stopped by an unforeseen {type(error).__name__}. There is no report.")
        return 3
    print(files["report.txt"], end="")
    return package1.ENDS[done["verdict"]]
