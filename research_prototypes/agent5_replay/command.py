"""Agent 5's recorded coal question, replayed offline (docs/AGENT5_REPLAY.md, package 1 of docs/agent-5-roadmap.md)

    python -m research_prototypes.agent5_replay --db COPY --record FILE --practice-dir DIR --out NEW_DIR

No model is asked and nothing leaves the machine. The inputs are only read. NEW_DIR gets report.json and report.txt, which hold post ids,
counts, ranks and tokens, and no text, title, address or search. Ends with 0 PASS, 1 FAIL, 2 refused or wrong usage, 3 NOT MEASURABLE."""

from __future__ import annotations

import json
import sqlite3
import sys

from research_prototypes.agent5_replay import inputs, replay
from shared import config

USAGE = "usage: python -m research_prototypes.agent5_replay --db COPY --record FILE --practice-dir DIR --out NEW_DIR"
FLAGS = ("--db", "--record", "--practice-dir", "--out")
ENDS = {"PASS": 0, "FAIL": 1, "NOT MEASURABLE": 3}
# what was reported on 2026-12-30: shown beside what is counted here, never used to decide anything
REPORTED = {"posts": 5593, "candidates": 265, "first": 100, "related": 48, "related_in_first": 35, "related_outside_first": 13, "tokens": 44397}


def _history(done: dict) -> dict:
    a, r = done["analysis"], done["replay"]
    here = {} if a is None else {
        "posts": r["posts"], "candidates": r["candidates"], "first": r["first"], "related": a["marks"]["related"],
        "related_in_first": a["first"]["related"], "related_outside_first": len(a["related_outside_first"]), "tokens": a["tokens"]["all"]}
    return {name: {"reported": value, "here": here.get(name), "same": here[name] == value if name in here else None}
            for name, value in REPORTED.items()}


def _stages(by_stage: dict) -> str:
    return ", ".join(f"{name} {n}" for name, n in by_stage.items() if n) or "none"


def text(done: dict) -> str:
    """The short report. Everything in it comes from `done`, which holds numbers and fixed words only."""
    out = [f"AGENT 5 · offline replay of {inputs.QUESTION}: {done['verdict']}"]
    if done["reason"]:
        out.append(f"Reason: {done['reason']}.")
    r, a = done["replay"], done["analysis"]
    if r["result"] == "FAIL":
        out.append("First difference: " + ", ".join(f"{k} {v}" for k, v in r["first_difference"].items()) + ". Nothing was analysed.")
    if r["result"] == "PASS":
        out.append(f"Replay: PASS. {r['searches']} searches, {r['candidates']} candidates and the first {r['first']} are the same posts in the same order "
                   f"({r['posts']} posts, {r['since']} … {r['until']}).")
    if a is None:
        return "\n".join(out) + "\n"
    m, first, second = a["marks"], a["first"], a["second_round_only"]
    out += [f"Marks: {m['marked']} posts, {m['related']} related. The owner's word applied to {m['owner_answers_applied']}, {m['owner_changed']} changed by it."
            + (f" PROVISIONAL: {m['owner_answers_open']} answers of the owner are open." if m["provisional"] else ""),
            f"First {first['posts']}: {first['related']} related, {first['unrelated']} unrelated, {first['unknown']} unknown (no mark).",
            f"Related, how far they came: {_stages(a['related_by_stage'])}.",
            f"  found by the old search ({a['found_before']['posts']}): {_stages(a['found_before']['by_stage'])}.",
            f"  missed by it ({a['missed_before']['posts']}): {_stages(a['missed_before']['by_stage'])}.",
            f"Only the second round brought {second['posts']} candidates, {second['related']} of them related; {second['in_first']['posts']} came into the first "
            f"{first['posts']}, {second['in_first']['related']} related.", "", f"Related, outside the first {first['posts']}:"]
    ways = {w["id"]: w for w in a["related_posts"]}
    for post in a["related_outside_first"]:
        out.append(f"  {post}: found by {ways[post]['found_by']} · " + ", ".join(f"search {k['search']}: {k['rank']} of {k['of']}" for k in ways[post]["ranks"]))
    t = a["tokens"]
    out += ["" if a["related_outside_first"] else "  none", "Tokens (calls, input, output):"]
    out += [f"  {name}: {c['calls']}, {c['input']}, {c['output']}" for name, c in t["by_call"].items()]
    out += [f"  all: {t['calls']}, {t['input']}, {t['output']} = {t['all']}", "", "Beside the report of 2026-12-30 (for information, decides nothing):"]
    out += [f"  {name}: reported {h['reported']}, here {h['here']}{'' if h['same'] else '  DIFFERENT'}" for name, h in done["history"].items()]
    return "\n".join(out) + "\n"


def _arguments(argv: list[str]) -> dict | None:
    given = dict(zip(argv[::2], argv[1::2]))
    return given if len(argv) == 2 * len(FLAGS) and set(given) == set(FLAGS) and all(v and not v.startswith("--") for v in given.values()) else None


def main(argv: list[str] | None = None) -> int:
    given = _arguments(sys.argv[1:] if argv is None else argv)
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
        done = _work(db, record_file, practice)
    except Exception as error:  # noqa: BLE001 — an unforeseen message or traceback could repeat a post or a search
        print(f"Stopped by an unforeseen {type(error).__name__}. Nothing was written.")
        return 3
    try:
        out.mkdir()                                  # fails if it appeared in the meantime
        for name, content in (("report.json", json.dumps(done, ensure_ascii=False, indent=1) + "\n"), ("report.txt", text(done))):
            with (out / name).open("x", encoding="utf-8") as file:
                file.write(content)
    except OSError as error:
        print(f"The report could not be written: {type(error).__name__}.")
        return 3
    print(text(done), end="")
    return ENDS[done["verdict"]]


def _work(db, record_file, practice) -> dict:
    files = {"db": db, "record": record_file, **inputs.mark_files(practice)}
    prints = {name: inputs.fingerprint(path) if path.is_file() else None for name, path in files.items()}
    try:
        record = inputs.record(record_file)
        limits = config.settings()["interpretation"]
        done = replay.run(inputs.open_copy(db), record, limits["max_sifted"], limits["max_read"], lambda: inputs.marks(practice))
    except inputs.NotMeasurable as error:
        done = {"verdict": "NOT MEASURABLE", "replay": {"result": "NOT MEASURABLE"}, "reason": str(error), "analysis": None}
    return {"question": inputs.QUESTION, **done, "history": _history(done), "inputs_sha256": prints, "sqlite": sqlite3.sqlite_version}
