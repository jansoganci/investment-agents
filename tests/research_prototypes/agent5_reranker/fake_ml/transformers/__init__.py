"""A stand-in for tests, not Transformers. Words are tokens; a score is the share of the question's words in the text, a little less for a longer text, so it can
be worked out again by hand from the two texts."""

import json
import os
import sys
import time
import zlib
from pathlib import Path

import torch
from torch import SETTINGS, STATE, done

PAD, CLS, SEP = 0, 2, 3


def words(text):
    return [10 + zlib.crc32(word[:4].casefold().encode()) % 40000 for word in text.split()]


class Tokenizer:
    def __init__(self, kind):
        self.extra = 2 if kind == "xlm-roberta" else 1                                            # </s></s> between the two
        self.is_fast = SETTINGS.get("fast", True)

    def num_special_tokens_to_add(self, pair):
        return SETTINGS.get("special", 2 + self.extra if pair else 2)

    def __call__(self, questions, documents, **how):
        assert how == {"add_special_tokens": True, "padding": True, "truncation": False, "return_attention_mask": True, "return_token_type_ids": False}
        rows = [[CLS, *words(q), *[SEP] * self.extra, *words(d), SEP] for q, d in zip(questions, documents, strict=True)]
        if SETTINGS.get("grows") and len(rows) > 1:                                               # counted otherwise than alone
            rows[-1].append(SEP)
        longest = max(map(len, rows))
        out = {"input_ids": [row + [PAD] * (longest - len(row)) for row in rows], "attention_mask": [[1] * len(row) + [0] * (longest - len(row)) for row in rows]}
        for name in SETTINGS.get("without", []):
            out.pop(name)
        return {**out, **({"token_type_ids": out["input_ids"]} if SETTINGS.get("type_ids") else {})}


class AutoTokenizer:
    @staticmethod
    def from_pretrained(folder, **how):
        assert how == {"use_fast": True, "local_files_only": True, "trust_remote_code": False} and os.path.isdir(folder)
        return Tokenizer(json.loads((Path(folder) / "config.json").read_text())["model_type"])


class Weight:
    def __init__(self, dtype):
        self.dtype, self.device = dtype, torch.device("cpu")


class Model:
    def __init__(self, dtype):
        self.weights, self.training, self.seen = [Weight(dtype), Weight(dtype)], True, []
        self.config = type("Config", (), {"num_labels": SETTINGS.get("labels", 1)})()

    def parameters(self):
        return iter(self.weights)

    def eval(self):
        self.training = SETTINGS.get("training", False)
        done("eval")

    def to(self, place):
        done(f"model to {place}")
        for weight in self.weights[SETTINGS.get("left_behind", 0):]:
            weight.device = torch.device(place)

    def __call__(self, input_ids, attention_mask):
        assert STATE["inference"] and not self.training and {input_ids.device.type, attention_mask.device.type} == {"mps"}
        rows, self.calls = input_ids.rows, getattr(self, "calls", 0) + 1
        done(f"forward {len(rows)}x{len(rows[0])}")
        fault = SETTINGS.get("fault") if self.calls == SETTINGS.get("at", 1) or SETTINGS.get("fault") == "backwards" else None
        if fault == "raises":
            raise RuntimeError("GİZLİMETİN")
        if fault == "memory":
            raise RuntimeError("MPS backend out of memory (MPS allocated: 3.2 GB) GİZLİMETİN")
        if fault == "operation":
            raise NotImplementedError("The operator 'aten::x' is not currently implemented for the MPS device")
        if fault == "crash":
            os._exit(9)
        if fault == "sleep":
            time.sleep(60)
        if fault == "swallow":
            SETTINGS["held"] = bytearray(b"1") * SETTINGS["bytes"]
            time.sleep(60)
        if fault == "prints":
            print("GİZLİMETİN"), print("GİZLİMETİN", file=sys.stderr)
        if fault == "network":
            import socket
            socket.create_connection(("127.0.0.1", 9), timeout=1)
        scores = []
        for row, mask in zip(rows, attention_mask.rows):
            row = [n for n, real in zip(row, mask) if real]
            cut = row.index(SEP)
            question, text = set(row[1:cut]), [n for n in row[cut:] if n != SEP]
            scores.append([len(question & set(text)) / len(question) - len(text) / 1e5 + SETTINGS.get("shift", 0) * self.calls])
        scores = {"missing": lambda: scores[1:], "more": lambda: [*scores, [0.5]], "two_labels": lambda: [[*s, 0.0] for s in scores], "flat": lambda: [s[0] for s in scores],
                  "nan": lambda: [[float("nan")], *scores[1:]], "inf": lambda: [[float("inf")], *scores[1:]], "minus_inf": lambda: [[float("-inf")], *scores[1:]],
                  "backwards": lambda: scores[::-1], "true": lambda: [[True], *scores[1:]]}.get(fault, lambda: scores)()
        kind = torch.long if fault == "other_precision" else self.weights[0].dtype
        return type("Output", (), {"logits": torch.Tensor(scores, kind, "cpu" if fault == "other_device" else "mps")})()


class AutoModelForSequenceClassification:
    @staticmethod
    def from_pretrained(folder, **how):
        kind = how.pop("dtype")
        assert how == {"use_safetensors": True, "attn_implementation": "sdpa", "output_loading_info": True, "local_files_only": True, "trust_remote_code": False}
        done(f"load {kind.name}")
        if SETTINGS.get("load") == "memory":
            raise RuntimeError("MPS backend out of memory")
        if SETTINGS.get("load") == "raises":
            raise OSError("GİZLİMETİN")
        name = SETTINGS.get("class") or json.loads((Path(folder) / "config.json").read_text())["architectures"][0]
        model = type(name, (Model,), {})(torch.float32 if SETTINGS.get("always_fp32") else kind)
        return model, {"missing_keys": [], "unexpected_keys": [], "mismatched_keys": [], "error_msgs": [], **SETTINGS.get("told", {})}
