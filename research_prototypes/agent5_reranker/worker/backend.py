"""The two real models behind the worker's protocol (docs/AGENT5_RERANKER_RUNTIME.md, "The real models"). Package 7b-1.

**Written and tested with stand-ins for the libraries only. No real model was ever loaded with it.**

torch and transformers are imported inside `load`, never on top, so this file can be read without them. Everything is taken from one local folder.
What does not fit exactly is refused with a fixed word: no other device, precision, version, model or source takes its place."""

from __future__ import annotations

import json
import os
import platform
import signal
import sys
import threading
import time
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from time import perf_counter

try:                                                           # inside the project's tests
    from . import resources
    from .worker import Problem, run
except ImportError:                                            # as a process of its own there is no package
    import resources
    from worker import Problem, run

RUNTIME = {"torch": "2.14.1", "transformers": "4.57.6", "tokenizers": "0.22.2", "safetensors": "0.8.0"}          # as in requirements.txt
PYTHON, MACOS = (3, 12), 14
LAST_RESORT = 660                                              # seconds after which the system ends this process, should nobody else have done so


@dataclass(frozen=True)
class Known:
    """What the publisher's own files and example say of a model. Both give one raw logit for each pair; higher is more relevant."""
    repository: str
    revision: str
    precision: str
    kind: str                                                  # `model_type` in config.json
    architecture: str
    special: int                                               # special tokens around one question and one text


KNOWN = {"E": Known("ytu-ce-cosmos/modernbert-tr-reranker", "d6aabbe061f1bf6cb796e317ecb6d9b8f7b96c54", "fp32", "modernbert",
                    "ModernBertForSequenceClassification", 3),        # [CLS] question [SEP] text [SEP]
         "F": Known("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e", "fp16", "xlm-roberta",
                    "XLMRobertaForSequenceClassification", 4)}        # <s> question </s></s> text </s>


# --- before anything heavy is imported --------------------------------------------------------------------------------

def _known(asked: dict) -> Known:
    known = KNOWN.get(asked.get("key")) if isinstance(asked, dict) else None
    if known is None or asked != {"key": asked["key"], "repository": known.repository, "revision": known.revision, "precision": known.precision, "device": "mps"}:
        raise Problem("model_not_supported")
    return known


def _config(folder, known: Known) -> None:
    """The project has held every file against its checksum; here only that the folder is the model asked for."""
    try:
        config = json.loads((Path(folder) / "config.json").read_text(encoding="utf-8"))
        fits = (config["model_type"], config["architectures"], len(config["id2label"])) == (known.kind, [known.architecture], 1) and "auto_map" not in config
    except (OSError, ValueError, KeyError, TypeError):
        fits = False
    if not fits:
        raise Problem("model_not_supported")


def _machine() -> None:
    """A Python for Intel under Rosetta says x86_64 and is refused too: it has no MPS."""
    try:
        system = int(platform.mac_ver()[0].split(".")[0])
    except ValueError:
        system = 0
    if (platform.system(), platform.machine()) != ("Darwin", "arm64") or system < MACOS or sys.version_info[:2] != PYTHON:
        raise Problem("runtime_unsupported")


def _versions() -> dict[str, str]:
    try:
        there = {name: metadata.version(name) for name in RUNTIME}
    except metadata.PackageNotFoundError:
        raise Problem("runtime_missing") from None
    if there != RUNTIME:
        raise Problem("runtime_unsupported")
    return {"python": platform.python_version(), "macos": platform.mac_ver()[0], **there}


def _named(error: Exception, otherwise: str) -> Problem:
    """A library's message never leaves; only which kind it was."""
    if isinstance(error, Problem):
        return error
    if isinstance(error, MemoryError) or "out of memory" in str(error).casefold():
        return Problem("out_of_memory")
    return Problem("runtime_unsupported" if isinstance(error, NotImplementedError) else otherwise)       # an operation MPS does not have


# --- the model --------------------------------------------------------------------------------------------------------

def load(request: dict) -> "Real":
    """Called by `worker.answer`. In this order, so that a wrong environment is found before gigabytes are read."""
    known = _known(request["model"])
    _config(request["folder"], known)
    _machine()
    versions = _versions()
    started = perf_counter()
    try:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
    except Exception as error:  # noqa: BLE001 — a library that is there but cannot be loaded fails in many ways
        raise _named(error, "runtime_unsupported") from None
    imported = perf_counter()
    if not torch.backends.mps.is_built() or not torch.backends.mps.is_available():
        raise Problem("no_mps")
    limits = request.get("run") or {}
    try:
        torch.set_num_threads(limits.get("threads", 4))
        if cap := limits.get("memory_cap_bytes"):              # without it PyTorch's own limit lies above the memory of a small Mac
            torch.mps.set_per_process_memory_fraction(min(1.0, cap / torch.mps.recommended_max_memory()))
        precision, local = {"fp32": torch.float32, "fp16": torch.float16}[known.precision], {"local_files_only": True, "trust_remote_code": False}
        tokenizer = AutoTokenizer.from_pretrained(request["folder"], use_fast=True, **local)
        # each tensor is read and converted by itself, so fp16 never stands beside a whole copy in fp32
        model, told = AutoModelForSequenceClassification.from_pretrained(
            request["folder"], dtype=precision, use_safetensors=True, attn_implementation="sdpa", output_loading_info=True, **local)
        if any(told.get(name) for name in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs")):
            raise Problem("model_not_whole")                   # what is missing would be filled with random numbers
        read = perf_counter()
        model.to("mps")
        model.eval()
        torch.mps.synchronize()
    except Exception as error:  # noqa: BLE001
        raise _named(error, "load_failed") from None
    seconds = {"import_seconds": imported - started, "read_seconds": read - imported, "to_device_seconds": perf_counter() - read}
    return Real(torch, tokenizer, model, known, precision, request["max_tokens"], versions, seconds)


class Real:
    """One loaded model, as `worker.answer` uses it."""

    def __init__(self, torch, tokenizer, model, known: Known, precision, limit: int, versions: dict, seconds: dict):
        self.torch, self.tokenizer, self.model, self.known, self.precision, self.limit = torch, tokenizer, model, known, precision, limit
        self.versions, self.seconds, self.counted = versions, seconds, {}
        weights = list(model.parameters())
        if type(model).__name__ != known.architecture or model.config.num_labels != 1 or model.training or not weights:
            raise Problem("model_not_supported")
        if any(w.device.type != "mps" or w.dtype != precision for w in weights):
            raise Problem("wrong_precision_or_device")
        if not tokenizer.is_fast or tokenizer.num_special_tokens_to_add(pair=True) != known.special:
            raise Problem("tokenizer_unsupported")

    def _encoded(self, question: str, documents: list[str]) -> dict[str, list[list[int]]]:
        """Question and text as a pair, in the tokenizer's own form for pairs, filled up to the longest. Never shortened here: `fit` did that in the open."""
        given = self.tokenizer([question] * len(documents), documents, add_special_tokens=True, padding=True, truncation=False, return_attention_mask=True,
                               return_token_type_ids=False)
        if set(given.keys()) != {"input_ids", "attention_mask"}:
            raise Problem("tokenizer_unsupported")
        ids, mask = given["input_ids"], given["attention_mask"]
        if len(ids) != len(documents) or [len(row) for row in ids] != [len(row) for row in mask] or len({len(row) for row in ids}) != 1:
            raise Problem("tokenizer_unsupported")
        return {"input_ids": ids, "attention_mask": mask}

    def length(self, question: str, document: str) -> int:
        n = self.counted[question, document] = sum(self._encoded(question, [document])["attention_mask"][0])
        return n

    def score(self, question: str, documents: list[str]) -> list[float]:
        """The raw logits, in the order of `documents`. They are on the processor when this returns, so its time is that of finished work."""
        torch, given = self.torch, self._encoded(question, documents)
        lengths = [sum(row) for row in given["attention_mask"]]
        if lengths != [self.counted.get((question, d)) for d in documents] or len(given["input_ids"][0]) > self.limit:
            raise Problem("wrong_tokens")                      # what is scored must be what was counted
        try:
            with torch.inference_mode():
                logits = self.model(**{name: torch.tensor(rows, dtype=torch.long, device="mps") for name, rows in given.items()}).logits
                if tuple(logits.shape) != (len(documents), 1) or logits.dtype != self.precision or logits.device.type != "mps":
                    raise Problem("wrong_scores")
                torch.mps.synchronize()
                rows = logits.to("cpu").to(torch.float32).tolist()          # first the copy, then the type: exact from fp16
        except Exception as error:  # noqa: BLE001
            raise _named(error, "failed") from None
        return [row[0] for row in rows]

    @property
    def about(self) -> dict:
        """Read after the work. The footprint should hold the memory of the graphics chip. If it is smaller than that alone, it does not, and then there is no
        figure; the two are never added."""
        mps, mine = self.torch.mps, resources.footprint()
        driver = mps.driver_allocated_memory()
        return {"versions": self.versions, "peak_memory_bytes": mine[1] if mine and mine[1] >= driver else None, "device": "mps", "precision": self.known.precision,
                "resources": {**self.seconds, "footprint_peak_bytes": mine[1] if mine else None, "resident_peak_bytes": resources.resident_peak(),
                              "mps_tensors_bytes": mps.current_allocated_memory(), "mps_driver_bytes": driver, "mps_recommended_bytes": mps.recommended_max_memory(),
                              "threads": self.torch.get_num_threads()}}


# --- the process ------------------------------------------------------------------------------------------------------

def _not_left_behind() -> None:
    """Should the project's process die without ending this one, it ends itself; and the system ends it after LAST_RESORT, whatever it does then."""
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(LAST_RESORT)
    parent = os.getppid()

    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(1)
        os._exit(1)
    threading.Thread(target=watch, daemon=True).start()


def main() -> int:
    _not_left_behind()
    return run(load)
