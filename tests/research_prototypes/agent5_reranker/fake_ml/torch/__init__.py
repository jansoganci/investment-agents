"""A stand-in for tests, not PyTorch: only what worker/backend.py uses, and a list of what was done in which order."""

import json
import types
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
SETTINGS = json.loads((HOME / "settings.json").read_text()) if (HOME / "settings.json").exists() else {}
EVENTS, STATE = [], {"inference": False, "threads": 99, "fraction": None}


def done(what):
    EVENTS.append(what)
    if SETTINGS.get("log"):
        with open(SETTINGS["log"], "a", encoding="utf-8") as file:
            file.write(what + "\n")


class dtype:
    def __init__(self, name):
        self.name = name


class device:
    def __init__(self, type):
        self.type = type


float32, float16, long = dtype("float32"), dtype("float16"), dtype("long")


class Tensor:
    def __init__(self, rows, dtype, place):
        self.rows, self.dtype, self.device = rows, dtype, device(place)

    @property
    def shape(self):
        out, rows = [], self.rows
        while isinstance(rows, list):
            out.append(len(rows))
            rows = rows[0] if rows else None
        return tuple(out)

    def to(self, what):
        if isinstance(what, str):
            done(f"copy to {what}")
            return Tensor(self.rows, self.dtype, what)
        return Tensor(self.rows, what, self.device.type)

    def tolist(self):
        assert self.device.type == "cpu"
        return self.rows


def tensor(rows, dtype, device):
    assert len({len(row) for row in rows}) == 1, "rows of different length"
    return Tensor(rows, dtype, device)


class inference_mode:
    def __enter__(self):
        STATE["inference"] = True

    def __exit__(self, *_):
        STATE["inference"] = False


def set_num_threads(n):
    STATE["threads"] = n


def get_num_threads():
    return STATE["threads"]


def _fraction(value):
    STATE["fraction"] = value
    done(f"limit {value:.3f}")


backends = types.SimpleNamespace(mps=types.SimpleNamespace(is_built=lambda: SETTINGS.get("built", True), is_available=lambda: SETTINGS.get("available", True)))
mps = types.SimpleNamespace(synchronize=lambda: done("synchronize"), set_per_process_memory_fraction=_fraction, recommended_max_memory=lambda: 10_000_000_000,
                            driver_allocated_memory=lambda: SETTINGS.get("driver", 1000), current_allocated_memory=lambda: 900)
if SETTINGS.get("broken_import"):
    raise RuntimeError("GİZLİMETİN")
