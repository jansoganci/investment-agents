"""The other side of the scoring: one request on stdin, one answer on stdout (docs/AGENT5_RERANKER.md, "Worker protocol").

It runs as a process of its own, later in an environment of its own, so this file needs the standard library only and nothing of the project.
It is told a question and texts under made-up references. It never learns which post a text is, how it was found or what anybody said of it.

**No model is built in yet** (package 7b): started by itself it answers `backend_not_built`. Nothing here stands in for a model."""

from __future__ import annotations

import json
import math
import os
import sys
from time import perf_counter

PROTOCOL = 1
# the only words an error may consist of: a message of a library could repeat a text
ERRORS = ("bad_request", "backend_not_built", "input_too_long", "wrong_scores", "network_refused", "failed")


class Problem(Exception):
    """`code` is one of ERRORS."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# --- texts -----------------------------------------------------------------------------------------------------------

def window(text: str, start: int, end: int, size: int) -> tuple[int, int]:
    """(from, to): at most `size` characters of `text` around text[start:end], as many before it as after it where the text allows. An
    edge inside a word moves to the next gap, but never into the part asked for; without a gap it stays. A part longer than `size` gives its middle."""
    if len(text) <= size:
        return 0, len(text)
    if end - start >= size:
        start += (end - start - size) // 2
        end = start + size
    a = min(max(0, start - (size - (end - start)) // 2), len(text) - size)
    b = a + size
    if a > 0 and not text[a - 1].isspace():
        a = next((i for i in range(a, start) if text[i].isspace()), a)
    if b < len(text) and not text[b].isspace():
        b = next((i for i in range(b, end, -1) if text[i - 1].isspace()), b)
    while a < start and text[a].isspace():
        a += 1
    while b > end and text[b - 1].isspace():
        b -= 1
    return a, b


def fit(question: str, pair: dict, length, limit: int) -> tuple[str, int, bool, bool]:
    """(document, its length with the question, shortened?, was some of the matching part lost?)

    `length(question, document)` counts the whole input as the model will see it, its special tokens included. The question and the title are
    never shortened. The body loses what stands furthest from the matching part. Nothing is cut silently by the tokenizer."""
    title, body, (start, end) = pair["title"], pair["body"], pair["match"]
    whole = f"{title}\n{body}"
    if (n := length(question, whole)) <= limit:
        return whole, n, False, False
    if length(question, f"{title}\n") > limit:
        raise Problem("input_too_long")
    low, high = 0, len(body)                                  # characters of the body: `low` fits, `high` does not
    while high - low > 1:
        middle = (low + high) // 2
        a, b = window(body, start, end, middle)
        low, high = (middle, high) if length(question, f"{title}\n{body[a:b]}") <= limit else (low, middle)
    while True:                                               # a longer text can have fewer tokens, so what was found is looked at again
        a, b = window(body, start, end, low) if low else (start, start)
        n = length(question, f"{title}\n{body[a:b]}")
        if n <= limit:
            return f"{title}\n{body[a:b]}", n, True, a > start or b < end
        low -= 1


# --- answering -------------------------------------------------------------------------------------------------------

def _checked(request) -> dict:
    try:
        ok = (request["protocol"] == PROTOCOL and isinstance(request["question"], str) and request["max_tokens"] > 0 and request["batch_size"] > 0
              and all(isinstance(p[k], str) for p in request["pairs"] for k in ("ref", "title", "body"))
              and all(0 <= p["match"][0] <= p["match"][1] <= len(p["body"]) for p in request["pairs"]))
    except (KeyError, TypeError, IndexError):
        ok = False
    if not ok:
        raise Problem("bad_request")
    return request


def _batch(given, documents: int) -> list:
    """The scores of one batch, if there is one finite number for each of its documents. Only here can it be seen that one batch gave too few and
    another too many: in the sum the scores would fit and belong to other documents."""
    try:
        ok = isinstance(given, list) and len(given) == documents and all(
            isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(score) for score in given)
    except OverflowError:                                     # a whole number too large for a score
        ok = False
    if not ok:
        raise Problem("wrong_scores")
    return given


def answer(request, load, synthetic: bool) -> dict:
    """`load(request)` gives the model: `length(question, document)`, `score(question, documents)` (a list, one number for each document in their order) and `about` (versions, peak memory)."""
    request = _checked(request)
    question, pairs, size = request["question"], request["pairs"], request["batch_size"]
    started = perf_counter()
    model = load(request)
    loaded = perf_counter()
    fitted = [fit(question, pair, model.length, request["max_tokens"]) for pair in pairs]
    ready = perf_counter()
    scores = []
    for at in range(0, len(pairs), size):
        documents = [text for text, *_ in fitted[at:at + size]]
        scores += _batch(model.score(question, documents), len(documents))
    done = perf_counter()
    return {"protocol": PROTOCOL, "synthetic": synthetic, "model": request["model"],
            "scores": [{"ref": pair["ref"], "score": score} for pair, score in zip(pairs, scores, strict=True)],
            "counters": {"documents": len(pairs), "batch_size": size, "input_tokens": sum(n for _, n, _, _ in fitted),
                         "longest_input": max((n for _, n, _, _ in fitted), default=0), "truncated": sum(cut for _, _, cut, _ in fitted),
                         "match_cut": sum(lost for *_, lost in fitted)},
            "seconds": {"load": loaded - started, "tokenize": ready - loaded, "score": done - ready}, "about": dict(model.about)}


def _no_network(event: str, args) -> None:
    """Python itself refuses to connect or to look up a name. This is no wall of the operating system: compiled code could go round it."""
    if event in ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto", "socket.bind"):
        raise Problem("network_refused")


def run(load, synthetic: bool = False) -> int:
    """The whole process. Whatever a library prints is lost; only the answer leaves."""
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    nowhere = os.open(os.devnull, os.O_WRONLY)
    os.dup2(nowhere, 1), os.dup2(nowhere, 2)
    sys.addaudithook(_no_network)
    try:
        said = answer(json.loads(sys.stdin.buffer.read().decode("utf-8")), load, synthetic)
    except Problem as problem:
        said = {"protocol": PROTOCOL, "error": problem.code}
    except ValueError:
        said = {"protocol": PROTOCOL, "error": "bad_request"}
    except Exception:  # noqa: BLE001 — its message could repeat a text
        said = {"protocol": PROTOCOL, "error": "failed"}
    json.dump(said, out)
    out.close()
    return 0


def _not_built(request):
    raise Problem("backend_not_built")


if __name__ == "__main__":
    sys.exit(run(_not_built))
