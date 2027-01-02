"""A worker for tests only: it speaks the real protocol (and runs the real worker's code), but its scores are made up. It stands outside the
prototype on purpose, so nothing there can fall back to it. `install` writes a script that --synthetic-worker can be pointed at."""

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def install(path: Path, **settings) -> Path:
    """`scores`: {"E": {last number of the title: score}, "F": …}; others get a fixed score from their letters. `fault`: one way to go wrong, `only`: for this model.
    `words_as`: tokens counted for each word. `spy`: a file that gets every request, one a line."""
    path.write_text(f"import sys\nsys.path.insert(0, {str(Path(__file__).parent)!r})\nimport fake_worker\nfake_worker.main({settings!r})\n", encoding="utf-8")
    return path


class Made:
    """Counts words as tokens, with three special ones."""

    def __init__(self, request, settings):
        self.scores, self.words_as = settings.get("scores", {}).get(request["model"]["key"], {}), settings.get("words_as", 1)
        self.about = {"versions": {"python": "3.0", "torch": "GİZLİMETİN"}, "peak_memory_bytes": 1}

    def length(self, question, document):
        return 3 + self.words_as * (len(question.split()) + len(document.split()))

    def score(self, question, documents):
        return [self.one(document) for document in documents]

    def one(self, document):
        number = re.findall(r"\d+", document.split("\n")[0])
        made = (sum(ord(c) * (i % 97 + 1) for i, c in enumerate(document)) % 10007) / 1e7
        return self.scores.get(int(number[-1]) if number else None, made)


def main(settings):
    sys.path.insert(0, str(ROOT / "research_prototypes" / "agent5_reranker" / "worker"))
    import worker

    fault = settings.get("fault")
    raw = sys.stdin.buffer.read()
    request = json.loads(raw)
    if settings.get("only") not in (None, request["model"]["key"]):
        fault = None
    if settings.get("spy"):
        with open(settings["spy"], "a", encoding="utf-8") as file:
            file.write(raw.decode() + "\n")
    if settings.get("touch"):                                    # an input that changes while the texts are scored
        with open(settings["touch"], "a", encoding="utf-8") as file:
            file.write(" ")
    if fault in ("network", "prints", "raises", "balanced"):                 # inside the real process around a model
        import io
        import os
        read, write = os.pipe()
        if os.fork() == 0:                                       # feeds the request back in; larger than a pipe holds
            os.close(read)
            with os.fdopen(write, "wb") as pipe:
                pipe.write(raw)
            os._exit(0)
        os.close(write)
        sys.stdin = io.TextIOWrapper(os.fdopen(read, "rb"))
        sys.exit(worker.run(lambda r: {"network": Online, "prints": Loud, "raises": Broken, "balanced": Balanced}[fault](r, settings), synthetic=True))
    if fault == "crash":
        print(request["pairs"][0]["body"], file=sys.stderr)
        sys.exit(1)
    if fault == "sleep":
        time.sleep(30)
    if fault == "garbage":
        print("GİZLİMETİN", request["question"])
        return
    if fault == "nothing":
        return
    try:
        said = worker.answer(request, lambda r: Made(r, settings), synthetic=True)
    except worker.Problem as problem:
        said = {"protocol": 1, "error": problem.code}
    rows = said.get("scores", [])
    if fault == "cut":
        print(json.dumps(said)[:-40])
        return
    {None: lambda: None, "missing": lambda: rows.pop(), "extra": lambda: rows.append({"ref": "c9999", "score": 1.0}),
     "twice": lambda: rows.append(dict(rows[0])), "instead": lambda: rows[1].update(ref=rows[0]["ref"]),
     "nan": lambda: rows[0].update(score=float("nan")), "inf": lambda: rows[0].update(score=float("inf")), "-inf": lambda: rows[0].update(score=float("-inf")),
     "huge": lambda: rows[0].update(score=10 ** 400), "true": lambda: rows[0].update(score=True), "word": lambda: rows[0].update(score="0.5"),
     "null": lambda: rows[0].update(score=None), "more": lambda: rows[0].update(text="x"), "list": lambda: rows.__setitem__(0, [1, 2]),
     "real": lambda: said.update(synthetic=False), "silent": lambda: said.pop("synthetic"), "other_model": lambda: said["model"].update(revision="main"),
     "other_form": lambda: said.update(protocol=2), "no_counters": lambda: said.pop("counters"), "fewer": lambda: said["counters"].update(documents=1),
     "too_long": lambda: said["counters"].update(longest_input=513), "own_error": lambda: said.update(error="GİZLİMETİN"),
     "flip": lambda: flip(rows, settings["state"]), "swap_late": lambda: swap_late(rows, settings["state"])}[fault]()
    print(json.dumps(said))


def second(state) -> bool:
    file = Path(state)
    again = file.exists()
    file.touch()
    return again


def flip(rows, state):
    if second(state):
        for row in rows:
            row["score"] = -row["score"]


def swap_late(rows, state):
    """In the second run only the two worst change places."""
    if second(state):
        a, b = sorted(rows, key=lambda r: r["score"])[:2]
        a["score"], b["score"] = b["score"], a["score"]


class Online(Made):
    def score(self, question, documents):
        import socket
        socket.create_connection(("127.0.0.1", 9), timeout=1)


class Loud(Made):
    def score(self, question, documents):
        print("GİZLİMETİN"), print("GİZLİMETİN", file=sys.stderr)
        return super().score(question, documents)


class Broken(Made):
    def score(self, question, documents):
        raise RuntimeError(documents[0])


class Balanced(Made):
    """The first batch gives one score too few and the second one too many: the sum is right."""

    def score(self, question, documents):
        given = super().score(question, documents)
        self.batch = getattr(self, "batch", 0) + 1
        return given[1:] if self.batch == 1 else [*given, 0.5] if self.batch == 2 else given
