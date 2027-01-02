"""Would a small local model order the same candidates better? (docs/AGENT5_RERANKER.md, package 7 of docs/agent-5-roadmap.md)

    python -m research_prototypes.agent5_reranker --db COPY --record FILE --practice-dir DIR --out NEW_DIR
        [--order-report FILE] [--runtime DIR --real-model E|F|E,F | --synthetic-worker FILE]

Packages 1 and 2 run first, with their own code, and what they refuse is refused here. --order-report is package 2's report.json, to hold this run
against it. --runtime is the folder of the models and --real-model says which of them may run: both are needed, and without them no model is
scored. --synthetic-worker is for tests: its scores are made up, every line says so and they never count. Nothing is downloaded and nothing in Agent 5 changes.
Ends with 0 a real model passes everything, 1 none does, 2 refused or wrong usage, 3 NOT MEASURABLE, which a synthetic run always is."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from time import perf_counter

from research_prototypes.agent5_order import command as package2
from research_prototypes.agent5_order import orders
from research_prototypes.agent5_replay import command as package1
from research_prototypes.agent5_replay import inputs, replay
from research_prototypes.agent5_replay.inputs import NotMeasurable
from research_prototypes.agent5_reranker import models, scores, texts, watch
from research_prototypes.agent5_reranker.worker import resources
from research_prototypes.agent5_reranker.scores import FAIL, NOT_MEASURABLE, NOT_RUN, PASS

USAGE = ("usage: python -m research_prototypes.agent5_reranker --db COPY --record FILE --practice-dir DIR --out NEW_DIR "
         "[--order-report FILE] [--runtime DIR --real-model E|F|E,F | --synthetic-worker FILE]")
MORE_FLAGS = ("--order-report", "--runtime", "--real-model", "--synthetic-worker")
CHOICES = {"E": ("E",), "F": ("F",), "E,F": ("E", "F")}
NAMES = {**orders.METHODS, "E": "ModernBERT-TR reranker", "F": "BGE reranker v2 m3"}


def _sha(part) -> str:
    """As package 2 makes its `results_sha256`."""
    return hashlib.sha256(json.dumps(part, sort_keys=True).encode()).hexdigest()


def _history(report: Path | None, before: dict) -> str:
    """Is this run of package 2 the one in its report? The report must fit its own checksum first: its results, same inputs, same results."""
    if report is None:
        return NOT_RUN
    old = inputs.load(report, "package 2's report")
    if not isinstance(old, dict) or not isinstance(old.get("results"), dict) or not isinstance(old.get("results_sha256"), str) or not isinstance(
            old.get("inputs_sha256"), dict):
        raise NotMeasurable("package 2's report holds no results")
    if _sha(old["results"]) != old["results_sha256"]:
        raise NotMeasurable("the results in package 2's report do not fit its own checksum")
    if old["inputs_sha256"] != before["inputs_sha256"]:
        raise NotMeasurable("package 2's report was made on other inputs")
    if old["results_sha256"] != before["results_sha256"]:
        raise NotMeasurable("package 2 does not give the results of its report again")
    return PASS


def _same_as_package_2(results: dict, before: dict) -> None:
    """The part of `results` that is package 2's, held against what package 2 gave in this run."""
    if _sha({**{k: v for k, v in results.items() if k != "described"}, "methods": {m: results["methods"][m] for m in orders.METHODS}}) != before["results_sha256"]:
        raise NotMeasurable("the four orders of package 2 came out differently here")


def _scored(model: models.Model, by: models.Scorer, question: str, pairs: list[dict], names: dict, days: dict, limit: int) -> tuple[dict, dict, list[float]]:
    """(scores, what is told about the run, seconds of both processes). Two processes, one after the other, each from the start."""
    (one, cold), (two, again) = models.twice(model, by, question, pairs)
    first, second = scores.checked(one["scores"], names), scores.checked(two["scores"], names)
    same = scores.compared(first, second, days, limit)
    told = {"repeat": same, "counters": one["counters"], "about": one["about"]}
    if not by.synthetic:
        told["processes"] = [models.processed(one, cold), models.processed(two, again)]
    return first, told, [cold, again, *(one["seconds"][k] for k in ("load", "tokenize", "score"))]


def _untouched(model: models.Model, synthetic: bool) -> dict:
    return {"name": NAMES[model.key], **model.named(), "synthetic": synthetic, "ranking": NOT_MEASURABLE, "quality": NOT_RUN, "hardware": NOT_RUN,
            "eligible": NOT_MEASURABLE, "reason": None, "repeat": None, "counters": None, "about": None, "processes": None, "measured": None}


def _model(model: models.Model, runtime, synthetic, question: str, pairs: list[dict], names: dict, days: dict, limit: int) -> tuple[dict | None, dict, dict | None]:
    """(scores or None, the part of the report, its seconds). A fault of one model says nothing about the other and never gives half an order."""
    done = _untouched(model, synthetic is not None)
    try:
        by = models.scorer(model, runtime, synthetic)
        found, told, (cold, again, load, tokenize, score) = _scored(model, by, question, pairs, names, days, limit)
    except watch.Stopped as error:
        if error.kind == "interrupted":
            raise KeyboardInterrupt from None
        return None, {**done, "reason": str(error), "processes": error.processes, "measured": error.measured(), "hardware": scores.hardware(error.measured())}, None
    except NotMeasurable as error:
        known = getattr(error, "processes", None)
        if known and scores.hardware(scores.together(known)) == FAIL:                     # it gave no order, but a limit was really broken
            done |= {"measured": scores.together(known), "hardware": FAIL}
        return None, {**done, "reason": str(error), "processes": known}, None
    seconds = {"cold": cold, "second_process": again, "load": load, "tokenize": tokenize, "score": score, "warm": None}
    done |= told
    if not by.synthetic:                                       # nobody can see from here whether the system's own jobs were disturbed: unknown is no pass
        done["measured"] = {**scores.together(told["processes"]), "model_bytes": sum((Path(by.folder) / f).stat().st_size for f in model.files)}
        done["hardware"] = scores.hardware(done["measured"])
    if told["repeat"]["first_places_different"]:
        return None, {**done, "reason": f"two runs gave another order of the first {limit}"}, seconds
    return found, {**done, "ranking": PASS}, seconds


def work(db: Path, record_file: Path, practice: Path, order_report: Path | None, runtime: Path | None, synthetic: Path | None,
         chosen_models: tuple = ("E", "F")) -> dict:
    """The whole report. `results` holds everything that must be the same in every run with the same scores; seconds stand apart."""
    started = perf_counter()
    report_print = inputs.fingerprint(order_report) if order_report else None

    def unchanged() -> None:
        files = {"db": db, "record": record_file, **inputs.mark_files(practice)}
        if {name: inputs.fingerprint(path) for name, path in files.items()} != before["inputs_sha256"] or (
                order_report and inputs.fingerprint(order_report) != report_print):
            raise NotMeasurable("an input changed while the tool ran")

    before = package2.work(db, record_file, practice)
    done = {"question": inputs.QUESTION, "verdict": NOT_MEASURABLE, "reason": None, "synthetic": synthetic is not None, "recommended": orders.BASE,
            "package_1": before["package_1"], "package_2": {"verdict": before["verdict"], "results_sha256": before["results_sha256"], "same_as_its_report": NOT_RUN},
            "replay": before["replay"], "labels": before["labels"], "models": None, "texts": None, "results": None, "results_sha256": None,
            "runtime_seconds": None, "inputs_sha256": before["inputs_sha256"], "order_report_sha256": report_print, "sqlite": before["sqlite"]}
    if before["results"] is None:
        return {**done, "reason": f"package 2 gave no orders: {before['reason']}"}
    try:
        done["package_2"]["same_as_its_report"] = _history(order_report, before)
        record, marks, limit = inputs.record(record_file), inputs.marks(practice), before["replay"]["limit"]
        archive, lists, days, again = package2._lists(db, record, limit)
        met, found = again.met, {method: orders.order(method, lists, days, archive, record) for method in orders.METHODS}
        for method, posts in found.items():
            orders.same_posts(method, posts, met)
        _same_as_package_2(orders.measure(found, met, marks, limit), before)
        by = texts.hits(archive, record, lists)
        chosen = {post: texts.prepare(archive.posts[post], by[post]) for post in met}
        names = texts.references(met)
        pairs = texts.pairs(chosen, names)
        unchanged()
        told, given, seconds, stopped, swap = {}, {}, {}, False, None                   # from here on a model is asked: everything it stands on was looked at above
        for key, model in models.MODELS.items():
            if key not in chosen_models:
                told[key] = {**_untouched(model, False), "ranking": NOT_RUN, "eligible": NOT_RUN, "reason": "not asked for (--real-model)"}
                continue
            if stopped:                                        # a machine that had to be protected once is left alone
                told[key] = {**_untouched(model, False), "reason": "not started: the run before it was stopped"}
                continue
            if swap is not None and ((now := resources.swap_used()) is None or now > swap):
                told[key], stopped = {**_untouched(model, False), "reason": "not started: swap grew, or could not be read, since the run before it"}, True
                continue
            one, told[key], seconds[key] = _model(model, runtime, synthetic, record.question, pairs, names, days, limit)
            swap = told[key]["processes"][-1]["swap_after_bytes"] if told[key]["processes"] else None
            stopped = (told[key]["reason"] or "").startswith("stopped: ")
            if one is not None:
                given[key], found[key] = one, orders.best_first(one, days)
                orders.same_posts(key, found[key], met)
        results = {**orders.measure(found, met, marks, limit, NAMES), "described": scores.described(found, met, marks, limit, given)}
        _same_as_package_2(results, before)                    # and once more at the end, with the inputs
        unchanged()
    except replay.Different:
        return {**done, "reason": "the searches did not give the recorded posts again"}
    except NotMeasurable as error:
        return {**done, "reason": str(error)}
    for key in given:
        told[key]["quality"] = results["methods"][key]["verdict"]
        told[key]["eligible"] = scores.eligible(told[key]["synthetic"], done["package_2"]["same_as_its_report"], PASS, told[key]["quality"], told[key]["hardware"])
    states = [told[key]["eligible"] for key in chosen_models]
    verdict = PASS if PASS in states else FAIL if set(states) == {FAIL} else NOT_MEASURABLE
    # the simplest that passes, as in package 2: one of its four orders goes before any model
    best = before["recommended"] if before["verdict"] == PASS else next((k for k in told if told[k]["eligible"] == PASS), orders.BASE)
    reason = {PASS: None, FAIL: "no model that was asked for passes both quality and machine"}.get(
        verdict, "synthetic scores never count" if synthetic else "no model has every part measured and passed")
    return {**done, "verdict": verdict, "reason": reason, "recommended": best, "models": told, "texts": texts.count(chosen, archive.posts), "results": results,
            "results_sha256": _sha(results), "runtime_seconds": {"models": seconds, "all": round(perf_counter() - started, 3)}}


# --- the short report ------------------------------------------------------------------------------------------------

def _table(results: dict) -> list[str]:
    out = [f"{'':<3}{'first 10':>9}{'20':>5}{'50':>5}{results['limit']:>5}{'unrel.':>8}{'unknown':>9}{'one search':>12}{'pairs':>8}"]
    for key, m in results["methods"].items():
        pairs = results["described"]["methods"][key]["pairwise"]["percent"]
        out.append(f"{key:<3}{m['recall_at']['10']['found']:>9}{m['recall_at']['20']['found']:>5}{m['recall_at']['50']['found']:>5}{m['recall']['found']:>5}"
                   f"{m['first']['unrelated']:>8}{m['first']['unknown']:>9}{m['single_search']['kept']:>9}/{m['single_search']['in_base']:<2}"
                   f"{'-' if pairs is None else pairs:>8}")
    return out


def text(done: dict) -> str:
    """Numbers, post ids and fixed words only."""
    out = [f"AGENT 5 · local reranker, {inputs.QUESTION}: {done['verdict']}"]
    if done["synthetic"]:
        out.append("SYNTHETIC SCORES: made up for a test. No model was run; nothing below says anything about a model.")
    if done["reason"]:
        out.append(f"Reason: {done['reason']}.")
    p2, r = done["package_2"], done["results"]
    out.append(f"Package 1: {done['package_1']}. Package 2: {p2['verdict']}; the same as its own report: {p2['same_as_its_report']}.")
    if r is None:
        return "\n".join([*out, "No model was compared. Today's order stays."]) + "\n"
    c, labels, t = r["candidates"], done["labels"], done["texts"]
    out += [f"Labels: {labels['status']}, {labels['marked']} posts marked, {labels['owner_answers_open']} answers of the owner open.",
            f"The same {c['posts']} candidates in every order: {c['related']} related, {c['unrelated']} unrelated, {c['unknown']} unknown (no mark).", "",
            f"Related posts of {r['methods'][orders.BASE]['recall']['of']} in the first places ({r['methods'][orders.BASE]['target']['needed']} needed in {r['limit']}):",
            *_table(r), ""]
    for key, m in done["models"].items():
        out.append(f"{key} · {m['name']}{' · SYNTHETIC' if m['synthetic'] else ''}: ranking {m['ranking']}, quality {m['quality']}, hardware {m['hardware']}, "
                   f"eligible {m['eligible']}" + (f". {m['reason']}" if m["reason"] else ""))
        if key in r["methods"]:
            q, s = r["methods"][key], r["methods"][key]["single_search"]
            out += [f"  against {orders.BASE}: related gained {package2._ids(q['related_gained'])}; lost {package2._ids(q['related_lost'])}; "
                    f"{q['unknown_gained']} unknown came in", f"  found by one search only: {s['kept']} of {s['in_base']} kept; lost {package2._ids(s['lost'])}",
                    f"  {m['counters']['truncated']} of {m['counters']['documents']} texts shortened to {models.MAX_TOKENS} tokens, the matching part cut in "
                    f"{m['counters']['match_cut']}"]
    out += ["", "Texts: " + ", ".join(f"{rule} {n}" for rule, n in t["rules"].items()) + f"; passages not found again {t['passages_not_located']}.",
            f"Recommended: {done['recommended']}. Nothing was changed; the order of Agent 5 stays until the owner says otherwise.",
            "Pairs: share of (related, unrelated) pairs in the right order, in percent; described only, no target.",
            f"Results {done['results_sha256']}", f"Seconds: {done['runtime_seconds']['all']}"]
    return "\n".join(out) + "\n"


def _arguments(argv: list[str]) -> dict | None:
    given = dict(zip(argv[::2], argv[1::2]))
    known = len(argv) == 2 * len(given) and set(package1.FLAGS) <= set(given) <= {*package1.FLAGS, *MORE_FLAGS}
    return given if known and all(v and not v.startswith("--") for v in given.values()) and not {"--runtime", "--synthetic-worker"} <= set(given) and (
        ("--runtime" in given) == ("--real-model" in given)) and given.get("--real-model", "E") in CHOICES else None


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
        report = inputs.input_file(given["--order-report"], "--order-report") if "--order-report" in given else None
        runtime = inputs.input_folder(given["--runtime"], "--runtime") if "--runtime" in given else None
        synthetic = inputs.input_file(given["--synthetic-worker"], "--synthetic-worker") if "--synthetic-worker" in given else None
        if runtime and (runtime == out or runtime in out.parents):
            raise inputs.Refused("--out is inside --runtime; the models stay as they are")
    except inputs.Refused as error:
        print(f"Refused: {error}. Nothing was written.")
        return 2
    try:
        with watch.interruptible():
            done = work(db, record_file, practice, report, runtime, synthetic, CHOICES[given.get("--real-model", "E,F")])
        files = {"report.json": json.dumps(done, ensure_ascii=False, indent=1) + "\n", "report.txt": text(done)}
        out.mkdir(mode=0o700)                        # fails if it appeared in the meantime
        for name, content in files.items():
            with os.fdopen(os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
                file.write(content)
    except Exception as error:  # noqa: BLE001 — an unforeseen message or traceback could repeat a post or a search
        print(f"Stopped by an unforeseen {type(error).__name__}. There is no report.")
        return 3
    except KeyboardInterrupt:
        print("Interrupted. There is no report.")
        return 3
    print(files["report.txt"], end="")
    return package1.ENDS[done["verdict"]]
