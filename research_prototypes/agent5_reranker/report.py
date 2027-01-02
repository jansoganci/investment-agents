"""The report of the test of the machine: its form, its checksum, and whether it holds a whole experiment (docs/AGENT5_RERANKER_RUNTIME.md, "The report").

The checksum finds a report that was cut, edited by accident or damaged. It is no signature: whoever changes a report on purpose can make a new one."""

from __future__ import annotations

import hashlib
import json

from research_prototypes.agent5_replay.inputs import NotMeasurable
from research_prototypes.agent5_reranker import models, samples, scores
from research_prototypes.agent5_reranker.worker import backend

SCHEMA = "agent5_reranker_benchmark.v1"                        # another form of the report gets another number
EMPTY = dict.fromkeys(("schema", "synthetic_texts", "model", "setup", "outcome", "reason", "hardware", "jobs", "limits", "stops", "threads", "idle_seconds", "measured",
                       "processes", "seconds", "speed", "counters", "about", "model_bytes", "repeat", "other_neighbours", "same_text", "obvious_questions", "published_example"))
SECONDS = ("cold", "outside_the_work", "import", "read_model", "to_device", "load", "tokenize", "score", "second_process", "warm_tokenize", "warm_score")
REPEAT = ("scores_different", "largest_difference", "places_different", "first_members_different", "first_places_different")


def _sha(part) -> str:
    return hashlib.sha256(json.dumps(part, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def sealed(report: dict) -> dict:
    return {**report, "report_sha256": _sha(report)}


def setup(key: str) -> dict:
    """What the test asks. The texts stand in the code; here only their checksum."""
    return {"candidates": samples.COUNT, "batch_size": models.BATCH, "max_tokens": models.MAX_TOKENS, "same_texts": samples.ALIKE, "questions": len(samples.CHECKS),
            "texts_sha256": _sha([samples.QUESTION, samples.candidates(), samples.checks(key)[0]])}


def _number(value, least: float = 0) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and least <= value < 1e15                       # NaN fails both


def _numbers(part, names, least: float = 0) -> bool:
    return isinstance(part, dict) and set(part) == set(names) and all(_number(v, least) for v in part.values())


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise NotMeasurable(f"the report {what}")


def _whole_experiment(r: dict) -> None:
    """Every part that a run to the end writes. It raises for the first that is missing or does not fit the others."""
    c, a, p, s, repeat = r["counters"], r["about"], r["processes"], r["seconds"], r["repeat"]
    _need(isinstance(p, list) and len(p) == 2 and all(isinstance(one, dict) and set(one) == set(scores.PROCESS) and one["state"] == "ended" for one in p),
          "does not hold two processes that ended")
    _need(all(one == scores.process(one, one["seconds"], one["own_seconds"], one["own_peak_bytes"]) for one in p) and a["peak_memory_bytes"] == p[0]["own_peak_bytes"],
          "holds a process whose figures do not fit each other")
    _need(all(_number(one["seconds"], 1e-9) and _number(one["own_seconds"], 1e-9) for one in p), "does not hold the time of both processes")
    _need(_numbers(c, ("documents", "batch_size", "input_tokens", "longest_input", "truncated", "match_cut")) and (c["documents"], c["batch_size"]) == (
        samples.COUNT, models.BATCH) and 0 < c["longest_input"] <= models.MAX_TOKENS and c["input_tokens"] > 0, "was not made on all candidates")
    _need(isinstance(a, dict) and (a.get("device"), a.get("precision")) == (r["model"]["device"], r["model"]["precision"])
          and all(a["versions"].get(name) == backend.RUNTIME[name] for name in ("torch", "transformers", "tokenizers")), "was made in another environment")
    _need(_numbers(s, SECONDS) and s["warm_score"] > 0 and s["score"] > 0 and (s["cold"], s["second_process"]) == (p[0]["seconds"], p[1]["seconds"])
          and s["load"] + s["tokenize"] + s["score"] <= s["cold"], "does not hold the times of a cold and a warm run")
    _need(_numbers(repeat, REPEAT), "does not say whether both processes agreed")
    _need(repeat["first_places_different"] == 0, "is of two processes that gave another order")
    _need(_numbers(r["other_neighbours"], ("scores_different", "largest_difference")) and _numbers(r["same_text"], ("texts", "scored_differently", "largest_difference"))
          and r["same_text"]["texts"] == samples.ALIKE and _number(r["model_bytes"], 1)
          and _numbers(r["speed"], ("documents_per_second", "tokens_per_second", "warm_documents_per_second")), "lacks a part of the experiment")
    obvious, published = r["obvious_questions"], r["published_example"]
    _need(set(obvious) == {"questions", "right", "orders"} and obvious["questions"] == len(obvious["orders"]) == len(samples.CHECKS)
          and (set(published) == {"published", "here", "near"} if r["model"]["key"] in samples.PUBLISHED else published is None), "lacks the obvious questions")


def judged(report, jobs_undisturbed: bool, allowed: dict[str, tuple]) -> str:
    """The verdict on the machine with the owner's word about the scheduled jobs, which is the only thing that word can add. `allowed`: the range of each setting."""
    _need(isinstance(report, dict) and report.get("schema") == SCHEMA, f"has no known form ({SCHEMA})")
    try:
        r = {k: v for k, v in report.items() if k != "report_sha256"}
        _need(_sha(r) == report.get("report_sha256"), "does not fit its own checksum")
        _need(set(r) == set(EMPTY), "has other parts than its form")
        key = r["model"]["key"]
        _need(key in models.MODELS and r["model"] == {"key": key, **models.MODELS[key].named()}, "is of another model")
        _need(r["synthetic_texts"] is True and r["setup"] == setup(key), "was made with other texts or settings")
        _need(r["limits"] == scores.limits() and all(_number(v) and allowed[k][0] <= v <= allowed[k][1] for k, v in (
            ("--threads", r["threads"]), ("--idle-seconds", r["idle_seconds"]), ("--stop-seconds", r["stops"]["seconds"]), ("--stop-memory", r["stops"]["memory_bytes"]))),
              "was made with other limits")
        _need(r["outcome"] in ("measured", "stopped") and isinstance(r["measured"], dict) and r["jobs"] == "UNKNOWN" and r["measured"]["jobs_undisturbed"] is None,
              "holds no finished measurement")
        _need(r["hardware"] == scores.hardware(r["measured"]) and isinstance(r["processes"], list), "does not fit its own verdict")
        if r["outcome"] == "measured":
            _whole_experiment(r)
            _need(r["reason"] is None and scores.together(r["processes"]) == r["measured"], "does not fit its own processes")
        verdict = scores.hardware({**r["measured"], "jobs_undisturbed": jobs_undisturbed})
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError, RecursionError):
        raise NotMeasurable("the report has another form") from None
    return scores.NOT_MEASURABLE if verdict == scores.PASS and r["outcome"] != "measured" else verdict                     # what was stopped is never a pass
