"""Can this Mac carry one real model beside its daily work? (docs/AGENT5_RERANKER_RUNTIME.md, "The test of the machine")

    python -m research_prototypes.agent5_reranker.benchmark --runtime DIR --real-model E|F --out NEW_DIR
        [--threads N] [--stop-seconds N] [--stop-memory BYTES] [--idle-seconds N]
    python -m research_prototypes.agent5_reranker.benchmark --report FILE --jobs undisturbed|disturbed

The first form runs one model on made-up news: no database, record, label or real text is needed or read. The second adds what only the owner can know,
and prints the verdict; it changes nothing. Ends with 0 the machine passes (only the second form can say so), 1 it fails, 2 refused or wrong usage,
3 NOT MEASURABLE. **No run on a real model has been made yet.**"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from research_prototypes.agent5_replay import command as package1
from research_prototypes.agent5_replay import inputs
from research_prototypes.agent5_replay.inputs import NotMeasurable
from research_prototypes.agent5_reranker import models, report, samples, scores, watch
from research_prototypes.agent5_reranker.worker import resources

USAGE = ("usage: python -m research_prototypes.agent5_reranker.benchmark --runtime DIR --real-model E|F --out NEW_DIR [--threads N] [--stop-seconds N] "
         "[--stop-memory BYTES] [--idle-seconds N]\n       python -m research_prototypes.agent5_reranker.benchmark --report FILE --jobs undisturbed|disturbed")
NEEDED, FIRST = {"--runtime", "--real-model", "--out"}, 100
# flag → (least, most, without it): nothing can be switched off
NUMBERS = {"--threads": (1, 8, watch.Limits.threads), "--stop-seconds": (60, 600, watch.Limits.seconds),
           "--stop-memory": (scores.MAX_MEMORY, 8_000_000_000, watch.Limits.memory), "--idle-seconds": (0, 600, 60)}
NEAR = 0.1                                                     # of the publisher's own scores: described only
# what became of the run; each is another thing to do next
OUTCOMES = {"measured": "both runs ended", "files": "the files of the model or its Python are missing or not the pinned ones", "runtime": "the environment cannot run the model",
            "worker": "the worker failed", "invalid": "what was measured cannot be used", "stopped": "stopped to protect the machine", "interrupted": "interrupted by hand"}
_RUNTIME = ("runtime_missing", "runtime_unsupported", "no_mps")


def _quiet(seconds: float) -> None:
    """Nothing is started on a machine whose swap already grows by itself: then the run could not be judged."""
    last, until = resources.swap_used(), time.monotonic() + seconds
    while last is not None and time.monotonic() < until:
        time.sleep(min(1.0, seconds))
        now = resources.swap_used()
        if now is not None and now > last:
            raise NotMeasurable("swap grew before anything was started; the machine was not quiet")
        last = now
    if last is None:
        raise NotMeasurable("swap cannot be read on this machine")


def _rate(count: int, seconds: float) -> float | None:
    return round(count / seconds, 2) if seconds > 0 else None


def _spread(alike: list[list[str]], found: dict[str, float]) -> dict:
    """The same text in several batches should get the same score."""
    apart = [max(found[name] for name in group) - min(found[name] for name in group) for group in alike]
    return {"texts": len(alike), "scored_differently": sum(d > 0 for d in apart), "largest_difference": max(apart)}


def _checked_pairs(given, pairs: list[dict]) -> dict[str, float]:
    """`scores.checked` names posts by number; here the made-up name is all there is."""
    names = {n: pair["ref"] for n, pair in enumerate(pairs)}
    if not isinstance(given, list):
        raise NotMeasurable("the worker's answer has another form")
    return {names[n]: score for n, score in scores.checked(given, names).items()}


def _obvious(key: str, given: list, asked: list[dict], related: list[set[str]]) -> tuple[dict, dict | None]:
    """(the obvious questions, the publisher's example). Described only: they say the model is wired up, not that it is good at market news."""
    if len(given) != len(asked):
        raise NotMeasurable("the worker's answer has another form")
    found = [_checked_pairs(rows, part["pairs"]) for rows, part in zip(given, asked)]
    ranked = [sorted(one, key=one.get, reverse=True) for one in found]
    right = [set(order[:len(yes)]) == yes for order, yes in zip(ranked, related)]
    published = None
    if key in samples.PUBLISHED:
        wanted, got = samples.PUBLISHED[key][2], [found[-1][pair["ref"]] for pair in asked[-1]["pairs"]]
        published = {"published": list(wanted), "here": got, "near": all(abs(a - b) <= NEAR for a, b in zip(wanted, got, strict=True))}
    return {"questions": len(related), "right": sum(right), "orders": [{"order": o, "related": sorted(yes), "right": ok} for o, yes, ok in zip(ranked, related, right)]}, published


def _told(key: str, by: models.Scorer, first: tuple[dict, float], second: tuple[dict, float], pairs, alike, asked, related) -> dict:
    """Everything of two runs that ended."""
    (one, cold), (two, again) = first, second
    a, b = _checked_pairs(one["scores"], pairs), _checked_pairs(two["scores"], pairs)
    number = {name: n for n, name in enumerate(sorted(a))}
    same = scores.compared(*({number[name]: s for name, s in part.items()} for part in (a, b)), dict.fromkeys(number.values(), ""), FIRST)
    if same["first_places_different"]:
        raise NotMeasurable(f"two runs gave another order of the first {FIRST}")
    if two["counters"] != one["counters"] or two["about"]["versions"] != one["about"]["versions"]:
        raise NotMeasurable("two runs counted other tokens, or ran in another environment")
    c, s, r = one["counters"], one["seconds"], one["about"].get("resources", {})
    obvious, published = _obvious(key, two["checks"], asked, related)
    processes = [models.processed(*first), models.processed(*second)]
    parts = {"import": r.get("import_seconds"), "read_model": r.get("read_seconds"), "to_device": r.get("to_device_seconds"), "load": s["load"], "tokenize": s["tokenize"], "score": s["score"]}
    return {"measured": scores.together(processes), "processes": processes,
            "seconds": {"cold": cold, "outside_the_work": cold - s["load"] - s["tokenize"] - s["score"], **parts, "second_process": again,
                        "warm_tokenize": two["warm"]["tokenize"], "warm_score": two["warm"]["score"]},
            "speed": {"documents_per_second": _rate(c["documents"], s["score"]), "tokens_per_second": _rate(c["input_tokens"], s["score"]),
                      "warm_documents_per_second": _rate(c["documents"], two["warm"]["score"])},
            "counters": c, "about": one["about"], "model_bytes": sum(p.stat().st_size for p in Path(by.folder).iterdir()), "repeat": same,
            "other_neighbours": {k: two["warm"][k] for k in ("scores_different", "largest_difference")}, "same_text": _spread(alike, a),
            "obvious_questions": obvious, "published_example": published}


def work(runtime: Path, key: str, limits: watch.Limits, idle: float) -> dict:
    done = {**report.EMPTY, "schema": report.SCHEMA, "synthetic_texts": True, "model": {"key": key, **models.MODELS[key].named()}, "setup": report.setup(key),
            "hardware": scores.NOT_RUN, "jobs": "UNKNOWN", "limits": scores.limits(), "stops": {"seconds": limits.seconds, "memory_bytes": limits.memory},
            "threads": limits.threads, "idle_seconds": idle}
    ended = lambda outcome, error, **more: {**done, **more, "outcome": outcome, "reason": str(error) or None}              # noqa: E731

    def failed(outcome: str, error: NotMeasurable) -> dict:
        """No experiment, so no verdict but one: a limit that was really broken until then."""
        known = getattr(error, "processes", None) or processes
        broken = bool(known) and scores.hardware(scores.together(known)) == scores.FAIL
        return ended(outcome, error, processes=known or None, hardware=scores.FAIL if broken else scores.NOT_MEASURABLE, measured=scores.together(known) if broken else None)
    try:
        by = models.scorer(models.MODELS[key], runtime, None, limits)
    except NotMeasurable as error:
        return ended("files", error)
    (pairs, alike), (asked, related), model = samples.candidates(), samples.checks(key), models.MODELS[key]
    processes: list[dict] = []
    try:
        _quiet(idle)
        # one process with nothing but the work: the cold start. Then a second one: the same, then warm, then the checks
        cold, again = models.twice(model, by, samples.QUESTION, pairs, {"warm": True, "checks": asked})
        processes = [models.processed(*cold), models.processed(*again)]
        told = _told(key, by, cold, again, pairs, alike, asked, related)
    except watch.Stopped as error:
        measured = error.measured()
        return ended("interrupted" if error.kind == "interrupted" else "stopped", error, measured=measured, processes=error.processes,
                     hardware=scores.NOT_MEASURABLE if error.kind == "interrupted" else scores.hardware(measured))
    except models.Refused as error:
        return failed("runtime" if error.code in _RUNTIME else "worker", error)
    except models.Failed as error:
        return failed("worker", error)
    except NotMeasurable as error:
        return failed("invalid", error)
    return {**done, **told, "outcome": "measured", "hardware": scores.hardware(told["measured"])}


# --- the short report ------------------------------------------------------------------------------------------------

def _shown(value, unit: str = "") -> str:
    return "unknown" if value is None else f"{value:,.2f}{unit}" if isinstance(value, float) else f"{value:,}{unit}"


def text(done: dict) -> str:
    """Numbers, versions and fixed words only."""
    m, name = done["measured"], done["model"]
    out = [f"AGENT 5 · test of the machine, model {name['key']} ({name['repository']}, {name['precision']}, {name['device']}): hardware {done['hardware']}",
           "Made-up texts only: nothing below says how good the model is with real news.", f"Outcome: {OUTCOMES[done['outcome']]}." + (f" {done['reason']}." if done["reason"] else "")]
    if m:
        out += [f"Cold start {_shown(m['cold_seconds'], ' s')} (limit {done['limits']['seconds']}); highest memory {_shown(m['peak_memory_bytes'], ' bytes')} "
                f"(limit {done['limits']['memory_bytes']:,}); swap {_shown(m['swap_before_bytes'])} → {_shown(m['swap_after_bytes'])} bytes, "
                f"highest growth seen {_shown(m['swap_rise_bytes'])}."]
    for n, one in enumerate(done["processes"] or [], 1):
        out.append(f"Process {n} ({one['state']}): peak from outside {_shown(one['outside_peak_bytes'])}, by its own word {_shown(one['own_peak_bytes'])}, apart "
                   f"{_shown(one['peak_bytes_apart'])} bytes; seconds from outside {_shown(one['seconds'])}, its own {_shown(one['own_seconds'])}; swap "
                   f"{_shown(one['swap_before_bytes'])} → {_shown(one['swap_after_bytes'])}, growth {_shown(one['swap_rise_bytes'])}.")
    if done["outcome"] == "measured":
        s, r, c, o, p = done["seconds"], done["repeat"], done["counters"], done["obvious_questions"], done["published_example"]
        out += ["Seconds: " + ", ".join(f"{k} {_shown(v)}" for k, v in s.items() if k != "cold"), "Speed: " + ", ".join(f"{k} {_shown(v)}" for k, v in done["speed"].items()),
                f"{c['documents']} texts in batches of {c['batch_size']}, {c['input_tokens']:,} tokens, longest {c['longest_input']}, {c['truncated']} shortened.",
                f"Second process: {r['scores_different']} scores differ, by {r['largest_difference']:.6f} at most. With other neighbours in the batch: "
                f"{done['other_neighbours']['scores_different']}, by {done['other_neighbours']['largest_difference']:.6f}. The same text in several batches: "
                f"{done['same_text']['scored_differently']} of {done['same_text']['texts']}, by {done['same_text']['largest_difference']:.6f}.",
                f"Obvious questions right: {o['right']} of {o['questions']}." + (f" The publisher's example: {'near' if p['near'] else 'NOT near'} its scores." if p else "")]
    return "\n".join([*out, "Were the scheduled jobs disturbed? Unknown here; look at their log, then run this command with --report and --jobs."]) + "\n"


def judged(file: Path, jobs: str) -> tuple[str, str]:
    """(verdict, text): the report with the owner's word added. The report stays as it is."""
    verdict = report.judged(inputs.load(file, "the report"), jobs == "undisturbed", NUMBERS)
    return verdict, f"Scheduled jobs {jobs} (the owner's word). Hardware {verdict}. The report was not changed.\n"


# --- the command ------------------------------------------------------------------------------------------------------

def _arguments(argv: list[str]) -> dict | None:
    given = dict(zip(argv[::2], argv[1::2]))
    if len(argv) != 2 * len(given):
        return None
    if set(given) == {"--report", "--jobs"}:
        return given if given["--jobs"] in ("undisturbed", "disturbed") else None
    if not NEEDED <= set(given) <= NEEDED | set(NUMBERS) or given["--real-model"] not in models.MODELS:
        return None
    for flag, (least, most, usual) in NUMBERS.items():
        value = given.get(flag, str(int(usual)))
        if not (value.isascii() and value.isdecimal() and least <= int(value) <= most):
            return None
        given[flag] = int(value)
    return given


def main(argv: list[str] | None = None) -> int:
    given = _arguments(sys.argv[1:] if argv is None else argv)
    if given is None:
        print(USAGE)
        return 2
    try:
        if "--report" in given:
            verdict, said = judged(inputs.input_file(given["--report"], "--report"), given["--jobs"])
            print(said, end="")
            return package1.ENDS[verdict]
        runtime = inputs.input_folder(given["--runtime"], "--runtime")
        out = inputs.new_folder(given["--out"], runtime)
    except inputs.Refused as error:
        print(f"Refused: {error}. Nothing was written.")
        return 2
    except NotMeasurable as error:
        print(f"NOT MEASURABLE: {error}.")
        return 3
    limits = watch.Limits(seconds=given["--stop-seconds"], memory=given["--stop-memory"], threads=given["--threads"])
    try:
        with watch.interruptible():
            done = report.sealed(work(runtime, given["--real-model"], limits, given["--idle-seconds"]))
        files = {"report.json": json.dumps(done, ensure_ascii=False, indent=1, allow_nan=False) + "\n", "report.txt": text(done)}
        out.mkdir(mode=0o700)
        for name, content in files.items():
            with os.fdopen(os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
                file.write(content)
    except KeyboardInterrupt:
        print("Interrupted. There is no report.")
        return 3
    except Exception as error:  # noqa: BLE001 — an unforeseen message could hold a path
        print(f"Stopped by an unforeseen {type(error).__name__}. There is no report.")
        return 3
    print(files["report.txt"], end="")
    return package1.ENDS.get(done["hardware"], 3)


if __name__ == "__main__":
    sys.exit(main())
