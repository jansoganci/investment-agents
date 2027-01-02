"""Runs the worker of a real model and watches the machine meanwhile (docs/AGENT5_RERANKER_RUNTIME.md, "Stopping").

A run is stopped, never slowed down or tried again, when swap grows, the worker takes more memory or time than allowed, the watching itself fails or
somebody interrupts. The worker never stays behind."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from time import perf_counter

from research_prototypes.agent5_replay.inputs import NotMeasurable
from research_prototypes.agent5_reranker.worker import resources

EVERY = 0.25                          # seconds between two looks
BLIND = 4                             # looks in a row without a figure: then the watching has failed
STOPS = {"swap": "swap grew", "memory": "the worker took more memory than allowed", "time": "the worker did not end in time",
         "watching": "the machine could not be watched", "interrupted": "it was interrupted"}


@dataclass(frozen=True)
class Limits:
    """Where a run is stopped. They lie above what a model must keep (scores.MAX_…), so that a model that misses a target can still be measured."""
    seconds: float = 300
    memory: int = 4_000_000_000
    threads: int = 4


@dataclass(frozen=True)
class Ended:
    code: int | None
    out: bytes
    seconds: float
    peak: int | None                  # the highest footprint seen from outside
    swap_before: int | None
    swap_after: int | None


class Stopped(NotMeasurable):
    """`kind` is one of STOPS; `ended` holds what was measured until then."""

    def __init__(self, kind: str, ended: Ended):
        super().__init__(f"stopped: {STOPS[kind]}")
        self.kind, self.ended = kind, ended

    def measured(self) -> dict:
        """For `scores.hardware`: only what stays true although the run did not end. Time counts when it was the reason; else nobody knows it."""
        return {"cold_seconds": self.ended.seconds if self.kind == "time" else None, "peak_memory_bytes": self.ended.peak,
                "swap_before_bytes": self.ended.swap_before, "swap_after_bytes": self.ended.swap_after, "jobs_undisturbed": None}


@contextmanager
def interruptible():
    """Ctrl-C and a plain `kill` of this process both end the worker first. Ctrl-C is set too, because a program started in the background ignores it."""
    def stop(*_):
        raise KeyboardInterrupt
    before = {sign: signal.signal(sign, stop) for sign in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        for sign, old in before.items():
            signal.signal(sign, old)


def _end(process: subprocess.Popen) -> None:
    """Politely first. It has a group of its own, so nothing it may have started is left either."""
    for sign, wait in ((signal.SIGTERM, 3), (signal.SIGKILL, 10)):
        try:
            os.killpg(process.pid, sign)
        except (ProcessLookupError, PermissionError):
            pass                                               # already gone
        try:
            process.wait(wait)
            break
        except subprocess.TimeoutExpired:
            continue


def run(command: list[str], data: bytes, env: dict[str, str], limits: Limits) -> Ended:
    """Raises `Stopped`, or OSError if the process cannot be started."""
    before = resources.swap_used()
    started, peak, blind = perf_counter(), None, 0
    now = lambda code, out: Ended(code, out, perf_counter() - started, peak, before, resources.swap_used())                 # noqa: E731
    if before is None:
        raise Stopped("watching", now(None, b""))
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd="/", start_new_session=True)
    # in a thread: `communicate` with a timeout forgets the rest of a request that did not fit into the pipe at once, and both sides wait for ever
    said: list[bytes] = []
    talk = threading.Thread(target=lambda: said.append(process.communicate(data)[0]), daemon=True)
    try:
        talk.start()
        while True:
            talk.join(EVERY)
            if not talk.is_alive():
                return now(process.returncode, said[0] if said else b"")
            use, swap = resources.footprint(process.pid), resources.swap_used()
            peak = max(use[1], peak or 0) if use else peak
            blind = 0 if use and swap is not None else blind + 1
            kind = ("swap" if swap is not None and swap > before else "memory" if use and use[1] > limits.memory
                    else "time" if perf_counter() - started > limits.seconds else "watching" if blind >= BLIND else None)
            if kind:
                raise Stopped(kind, now(None, b""))
    except KeyboardInterrupt:
        raise Stopped("interrupted", now(None, b"")) from None
    finally:
        if talk.is_alive() or process.poll() is None:
            _end(process)
            talk.join(5)
