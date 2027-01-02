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
from research_prototypes.agent5_reranker import scores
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
    code: int | None                  # None: it did not end by itself
    out: bytes
    seconds: float
    peak: int | None                  # the highest footprint seen from outside
    swap_before: int | None
    swap_after: int | None            # read when the process is gone
    rise: int | None = 0              # how far swap ever stood above an earlier look; None: never seen to grow, but a look was missed
    started: bool = True

    def figures(self) -> dict:
        """The watcher's part of `scores.process`."""
        state = "not started" if not self.started else "stopped" if self.code is None else "crashed" if self.code else "ended"
        return {"state": state, "outside_peak_bytes": self.peak, "swap_before_bytes": self.swap_before, "swap_after_bytes": self.swap_after, "swap_rise_bytes": self.rise}


class Stopped(NotMeasurable):
    """`kind` is one of STOPS; `ended` is the process that was running then, `earlier` what is known of the ones before it."""

    def __init__(self, kind: str, ended: Ended, earlier: list[dict] = ()):
        super().__init__(f"stopped: {STOPS[kind]}")
        self.kind, self.ended, self.processes = kind, ended, [*earlier, scores.process(ended.figures(), ended.seconds)]

    def measured(self) -> dict:
        """For `scores.hardware`: what stays true although the run did not end. Time counts when it was the reason."""
        return {**scores.together(self.processes), **({"cold_seconds": self.ended.seconds} if self.kind == "time" else {})}


def trouble(process: dict, memory: int) -> str | None:
    """Why nothing may be started after this process: what the looks missed can show in the figures of its end."""
    rise, peaks = scores.swap_rise([process]), [process.get("outside_peak_bytes"), process.get("own_peak_bytes")]
    return "swap" if rise else "memory" if any(p and p > memory for p in peaks) else "watching" if rise is None or peaks[0] is None else None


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
    before = lowest = resources.swap_used()
    started, peak, rise, missed, blind, kind = perf_counter(), None, 0, False, 0, None
    if before is None:
        raise Stopped("watching", Ended(None, b"", 0.0, None, None, None, None, started=False))

    def look() -> bool:
        """Swap once more. Growth counts from the lowest it was, so that a fall does not hide it."""
        nonlocal lowest, rise, missed
        if (swap := resources.swap_used()) is None:
            missed = True
            return False
        lowest, rise = min(lowest, swap), max(rise, swap - lowest)
        return True

    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd="/", start_new_session=True)
    # in a thread: `communicate` with a timeout forgets the rest of a request that did not fit into the pipe at once, and both sides wait for ever
    said: list[bytes] = []
    talk = threading.Thread(target=lambda: said.append(process.communicate(data)[0]), daemon=True)
    try:
        talk.start()
        while kind is None:
            use, swap = resources.footprint(process.pid), look()          # the first look is at once, so that a short process is seen too
            peak = max(use[1], peak or 0) if use else peak
            blind = 0 if use and swap else blind + 1
            kind = ("swap" if rise else "memory" if use and use[1] > limits.memory else "time" if perf_counter() - started > limits.seconds
                    else "watching" if blind >= BLIND else None)
            if kind is None:
                talk.join(EVERY)
                if not talk.is_alive():
                    break
    except KeyboardInterrupt:
        kind = "interrupted"
    finally:
        seconds = perf_counter() - started
        if talk.is_alive() or process.poll() is None:
            _end(process)
            talk.join(5)
    after = resources.swap_used()                              # what grew between the last look and the end
    missed, rise = missed or after is None, rise if after is None else max(rise, after - lowest)
    ended = Ended(None if kind else process.returncode, said[0] if said and not kind else b"", seconds, peak, before, after, rise or (None if missed else 0))
    if kind:
        raise Stopped(kind, ended)
    return ended
