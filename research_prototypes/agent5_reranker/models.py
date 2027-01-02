"""The two models of package 7, pinned, and the way to the process that runs them (docs/AGENT5_RERANKER.md).

Neither was downloaded or run yet: `worker/backend.py` is written, tested with stand-ins only. Nothing here downloads: a missing or other file is refused, and nothing takes its place."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from research_prototypes.agent5_replay import inputs
from research_prototypes.agent5_replay.inputs import NotMeasurable
from research_prototypes.agent5_reranker import scores, watch
from research_prototypes.agent5_reranker.worker import resources, worker

WORKER = Path(worker.__file__).resolve()
MAX_TOKENS = 512                      # question, document and special tokens together
BATCH = 8
TIMEOUT = 600                         # seconds: a stop for a process that hangs. The limit a model must keep is scores.MAX_SECONDS
# the whole environment of the process: nothing of ours, so no key either, and every library told to stay offline and silent. /var/empty: no token or
# cache of this user is found. MPS_FALLBACK 0: an operation the graphics chip does not have is an error and not done by the processor unseen
ENVIRONMENT = {"PATH": "/usr/bin:/bin", "LC_ALL": "en_US.UTF-8", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
               "DO_NOT_TRACK": "1", "TOKENIZERS_PARALLELISM": "false", "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "HF_HUB_DISABLE_XET": "1", "HF_HOME": "/var/empty",
               "PYTORCH_ENABLE_MPS_FALLBACK": "0"}


RESOURCES = ("import_seconds", "read_seconds", "to_device_seconds", "footprint_peak_bytes", "resident_peak_bytes", "mps_tensors_bytes", "mps_driver_bytes",
             "mps_recommended_bytes", "threads")


@dataclass(frozen=True)
class Model:
    key: str
    repository: str
    revision: str
    precision: str
    device: str
    files: dict[str, str]             # all that may be in its folder → checksum the publisher's page gives ("sha256:…", or "git:…" for small files)

    def named(self) -> dict:
        return {"repository": self.repository, "revision": self.revision, "precision": self.precision, "device": self.device}


MODELS = {m.key: m for m in (
    Model("E", "ytu-ce-cosmos/modernbert-tr-reranker", "d6aabbe061f1bf6cb796e317ecb6d9b8f7b96c54", "fp32", "mps", {
        "config.json": "git:b528ced33a515b6a28876b3d2bfb6c80ae5b74b7",
        "model.safetensors": "sha256:2812024cade009f09540400dd4056e92e6472575c211fdc4af057a4ea8a6bf8d",
        "special_tokens_map.json": "git:bd85fca2d9e2f7f58b69e30e1dc47eda2ba0b2a5",
        "tokenizer.json": "git:3362b6918be48ff4eb1c1f47b475bdf83cc97be2",
        "tokenizer_config.json": "git:e8075085fe395b16b284351c2886d47b6a053bf7"}),
    Model("F", "BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e", "fp16", "mps", {
        "config.json": "git:9f62673cb00ec41dcec8947b9ed16f6f2eb23ba2",
        "model.safetensors": "sha256:d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286",
        "sentencepiece.bpe.model": "sha256:cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
        "special_tokens_map.json": "git:b1879d702821e753ffe4245048eee415d54a9385",
        "tokenizer.json": "sha256:69564b696052886ed0ac63fa393e928384e0f8caada38c1f4864a9bfbf379c15",
        "tokenizer_config.json": "git:328a00a9a560aadcf2a3064f917517359eb3cc26"}))}


@dataclass(frozen=True)
class Scorer:
    """Who gives the scores. `synthetic` can only be asked for by name, and everything it touches says so."""
    command: list[str]
    synthetic: bool
    folder: str | None = None
    limits: watch.Limits = watch.Limits()            # for a real model only


class Failed(NotMeasurable):
    """The worker ended without a usable answer."""


class Refused(NotMeasurable):
    """The worker answered with one of its own words."""

    def __init__(self, code: str):
        super().__init__(f"the worker refused: {code}")
        self.code = code


def _checksum(path: Path, kind: str) -> str:
    if kind == "sha256":
        return inputs.fingerprint(path)
    content = path.read_bytes()                                       # git's name for a file; only the small ones have no other
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


def scorer(model: Model, runtime: Path | None, synthetic: Path | None, limits: watch.Limits = watch.Limits()) -> Scorer:
    """Refuses with a reason; never offers something else. `runtime` holds `env/bin/python` and `models/<key>/`."""
    if synthetic is not None:
        return Scorer([sys.executable, "-I", str(synthetic)], True)
    if runtime is None:
        raise NotMeasurable("no runtime was given (--runtime), and nothing stands in for it")
    python, folder = runtime / "env" / "bin" / "python", runtime / "models" / model.key
    if not python.is_file():
        raise NotMeasurable("the runtime has no Python of its own")
    if not folder.is_dir():
        raise NotMeasurable("the files of the model are not there")
    if folder.is_symlink() or folder.parent.is_symlink() or any(p.is_symlink() for p in folder.rglob("*")):
        raise NotMeasurable("the folder of the model is or holds a link; the files must lie there themselves")
    there = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if not p.is_dir()}
    if there != set(model.files):                                     # also keeps out code and pickled weights
        raise NotMeasurable(f"the folder of the model does not hold exactly the pinned files: {len(set(model.files) - there)} missing, "
                            f"{len(there - set(model.files))} more")
    for name, wanted in model.files.items():
        kind, _, digest = wanted.partition(":")
        if _checksum(folder / name, kind) != digest:
            raise NotMeasurable(f"{name} of the model is not the pinned file")
    return Scorer([str(python), "-I", str(WORKER)], False, str(folder), limits)


def _watched(by: Scorer, request: dict) -> watch.Ended:
    """One real model at a time: a lock on the folder of the models, which writes nothing and ends with this process, whatever ends it."""
    lock = os.open(Path(by.folder).parent, os.O_RDONLY)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise NotMeasurable("another run is using the models") from None
        return watch.run(by.command, json.dumps(request).encode(), {**ENVIRONMENT, "OMP_NUM_THREADS": str(by.limits.threads)}, by.limits)
    finally:
        os.close(lock)


def ask(model: Model, by: Scorer, question: str, pairs: list[dict], more: dict | None = None) -> tuple[dict, float]:
    """(the checked answer, seconds from starting the process to its end). The texts go through a pipe, never through a file. `more`: what else a real
    model is to do in the same process (`worker._more`)."""
    request = {"protocol": worker.PROTOCOL, "model": {"key": model.key, **model.named()}, "folder": by.folder, "max_tokens": MAX_TOKENS,
               "batch_size": BATCH, "question": question, "pairs": pairs}
    if not by.synthetic:
        request["run"] = {"threads": by.limits.threads, "memory_cap_bytes": by.limits.memory, **(more or {})}
        try:
            ended = _watched(by, request)
        except OSError:
            raise Failed("the worker could not be started") from None
        if kind := watch.trouble(ended.figures(), by.limits.memory):       # before its answer: a crash must not hide that the machine suffered
            raise watch.Stopped(kind, ended)
        try:
            if ended.code:
                raise Failed("the worker crashed")
            return {**_answer(ended.out, request, False), "watched": ended.figures()}, ended.seconds
        except NotMeasurable as error:
            error.processes = [scores.process(ended.figures(), ended.seconds)]
            raise
    started = perf_counter()
    try:
        ended = subprocess.run(by.command, input=json.dumps(request).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               timeout=TIMEOUT, env=ENVIRONMENT, cwd="/", check=False)
    except subprocess.TimeoutExpired:
        raise NotMeasurable("the worker did not end in time") from None
    except OSError:
        raise Failed("the worker could not be started") from None
    seconds = perf_counter() - started
    if ended.returncode:
        raise Failed("the worker crashed")
    return _answer(ended.stdout, request, by.synthetic), seconds


def twice(model: Model, by: Scorer, question: str, pairs: list[dict], more: dict | None = None) -> tuple[tuple[dict, float], tuple[dict, float]]:
    """Two processes, one after the other, each from the start; `more` is for the second. The second is not started when the first one or the time since then
    gives a reason to stop. Whatever is raised knows the figures of every process until then (`processes`)."""
    first, earlier = ask(model, by, question, pairs), []
    if "watched" in first[0]:
        earlier = [processed(*first)]
        kind, after, now = watch.trouble(earlier[0], by.limits.memory), earlier[0]["swap_after_bytes"], resources.swap_used()
        if kind := kind or ("watching" if now is None else "swap" if now > after else None):
            raise watch.Stopped(kind, watch.Ended(None, b"", 0.0, None, now, now, started=False), earlier)
    try:
        return first, ask(model, by, question, pairs, *([more] if more else []))
    except watch.Stopped as error:
        raise watch.Stopped(error.kind, error.ended, earlier) from None
    except NotMeasurable as error:
        error.processes = [*earlier, *getattr(error, "processes", [])]
        raise


def processed(said: dict, seconds: float) -> dict:
    """`scores.process` of an answer of `ask`. What the worker did after its first scores counts as its own time as well; the checks are not timed."""
    own = sum(said["seconds"].values()) + sum(said.get("warm", {}).get(k, 0) for k in ("tokenize", "score"))
    return scores.process(said.get("watched", {}), seconds, own, said["about"]["peak_memory_bytes"])


def _answer(raw: bytes, request: dict, synthetic: bool) -> dict:
    """Only what has the agreed form is taken over; of a fault nothing is repeated but its kind."""
    try:
        said = json.loads(raw.decode("utf-8"), object_pairs_hook=inputs._once)
    except (ValueError, RecursionError):
        raise Failed("the worker's answer cannot be read") from None
    if not isinstance(said, dict) or said.get("protocol") != worker.PROTOCOL:
        raise NotMeasurable("the worker's answer has another form")
    if "error" in said:
        raise Refused(said["error"] if said["error"] in worker.ERRORS else "unknown")
    if said.get("synthetic") is not synthetic:
        raise NotMeasurable("the answer comes from a synthetic worker" if not synthetic else "the answer does not say that it is synthetic")
    if said.get("model") != request["model"]:
        raise NotMeasurable("the worker answered for another model")
    counters, seconds, about = said.get("counters"), said.get("seconds"), said.get("about")
    if not (isinstance(said.get("scores"), list) and _numbers(counters, ("documents", "batch_size", "input_tokens", "longest_input", "truncated", "match_cut"), int)
            and _numbers(seconds, ("load", "tokenize", "score"), (int, float)) and isinstance(about, dict)):
        raise NotMeasurable("the worker's answer has another form")
    if counters["documents"] != len(request["pairs"]) or counters["longest_input"] > request["max_tokens"]:
        raise NotMeasurable("the worker's counters do not fit what it was given")
    if not synthetic and (about.get("device"), about.get("precision")) != (request["model"]["device"], request["model"]["precision"]):
        raise NotMeasurable("the model ran on another device or in another precision than asked")
    more = {name: said.get(name) for name in ("warm", "checks") if name in request.get("run", {})}
    if "checks" in more and not isinstance(more["checks"], list) or "warm" in more and not _numbers(more["warm"], ("tokenize", "score", "scores_different", "largest_difference"), (int, float)):
        raise NotMeasurable("the worker's answer has another form")
    return {"scores": said["scores"], "counters": counters, "seconds": seconds, "about": _about(about), **more}


def _numbers(part, names: tuple, kind) -> bool:
    return isinstance(part, dict) and set(part) == set(names) and all(
        isinstance(v, kind) and not isinstance(v, bool) and 0 <= v < 1e12 for v in part.values())


def _about(about: dict) -> dict:
    """Versions, peak memory and, of a real model, its device and plain figures; anything that could be more than that is left out."""
    versions = about.get("versions") if isinstance(about.get("versions"), dict) else {}
    memory = about.get("peak_memory_bytes")
    return {"versions": {k: v for k, v in sorted(versions.items()) if k in ("python", "torch", "transformers", "tokenizers", "macos")
                         and isinstance(v, str) and re.fullmatch(r"[0-9][\w.+-]{0,30}", v, re.ASCII)},
            "peak_memory_bytes": memory if isinstance(memory, int) and not isinstance(memory, bool) and memory > 0 else None,
            **{k: about[k] for k, known in (("device", ("mps",)), ("precision", ("fp32", "fp16"))) if about.get(k) in known},
            **({"resources": {k: about["resources"][k] for k in RESOURCES if _numbers({k: about["resources"].get(k)}, (k,), (int, float))}}
               if isinstance(about.get("resources"), dict) else {})}
