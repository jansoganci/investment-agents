"""The code around the two real models, with stand-ins for the libraries. Nothing here says anything about a real model."""

import json
import platform
import re
import sys

import pytest

from research_prototypes.agent5_reranker import models
from research_prototypes.agent5_reranker.worker import backend, resources, worker
from tests.research_prototypes.agent5_reranker import fake_runtime

QUESTION = "Çin'de kömür üretimi neden azaldı?"


@pytest.fixture
def place(tmp_path, monkeypatch):
    """`place(key, **settings)` → a request for that model; the stand-ins are then what `import torch` finds."""
    monkeypatch.setattr(backend, "_machine", lambda: None)
    for name in ("torch", "transformers"):
        monkeypatch.delitem(sys.modules, name, raising=False)

    def _place(key="E", versions=None, config=None, run=None, pairs=None, **settings):
        site = tmp_path / "site"
        site.mkdir()
        monkeypatch.syspath_prepend(str(fake_runtime.libraries(site, versions, **settings)))
        folder = fake_runtime.model_files(tmp_path / "models" / key, key, monkeypatch, config)
        return {"protocol": 1, "model": {"key": key, **models.MODELS[key].named()}, "folder": str(folder), "max_tokens": 512, "batch_size": 8, "question": QUESTION,
                "pairs": pairs or pairs_of("Kömür madenleri kapandı", "Kahve satışı arttı"), **({"run": run} if run else {})}
    yield _place
    for name in ("torch", "transformers"):
        sys.modules.pop(name, None)


def pairs_of(*texts, title="Başlık"):
    return [{"ref": f"c{n}", "title": title, "body": text, "match": [0, 0]} for n, text in enumerate(texts, 1)]


def events():
    return sys.modules["torch"].EVENTS


def state():
    return sys.modules["torch"].STATE


def answer(request):
    return worker.answer(request, backend.load, False)


def refused(request, code):
    with pytest.raises(worker.Problem) as error:
        answer(request)
    assert error.value.code == code and code in worker.ERRORS


def expected(question, title, body):
    """The stand-in's score, worked out from the texts."""
    words = sys.modules["transformers"].words
    asked, text = set(words(question)), words(f"{title}\n{body}")
    return len(asked & set(text)) / len(asked) - len(text) / 1e5


# --- which model

def test_both_sides_mean_the_same_two_models():
    assert set(backend.KNOWN) == set(models.MODELS) == {"E", "F"}
    for key, known in backend.KNOWN.items():
        m = models.MODELS[key]
        assert (known.repository, known.revision, known.precision, "mps") == (m.repository, m.revision, m.precision, m.device)


def test_the_list_of_packages_holds_the_versions_the_worker_asks_for():
    lines = (models.WORKER.parent / "requirements.txt").read_text().splitlines()
    pinned = dict(line.split("==") for line in lines if line and not line.startswith("#"))
    assert {name: pinned[name] for name in backend.RUNTIME} == backend.RUNTIME and all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in pinned.values())


@pytest.mark.parametrize("changed", [{"key": "G"}, {"key": None}, {"repository": "x/y"}, {"revision": "main"}, {"precision": "fp16"}, {"device": "cpu"}, {"more": 1}])
def test_another_model_revision_precision_or_device_is_refused(place, changed):
    request = place()
    request["model"].update(changed)
    refused(request, "model_not_supported")
    assert "torch" not in sys.modules                                                              # found before anything heavy was imported


@pytest.mark.parametrize("config", [{"model_type": "bert"}, {"architectures": ["ModernBertModel"]}, {"architectures": None}, {"id2label": {"0": "a", "1": "b"}},
                                    {"id2label": {}}, {"auto_map": {"AutoModel": "modeling.py"}}])
def test_a_folder_with_another_kind_of_model_is_refused(place, config):
    refused(place(config=fake_runtime.config_of("E", **config)), "model_not_supported")
    assert "torch" not in sys.modules


@pytest.mark.parametrize("config", [b"{", b"[]", b"\xff"])
def test_a_config_that_cannot_be_read(place, config):
    refused(place(config=config), "model_not_supported")


def test_the_files_of_the_other_model_are_refused(place):
    refused(place("E", config=fake_runtime.config_of("F")), "model_not_supported")


# --- which environment

@pytest.mark.parametrize("name", list(backend.RUNTIME))
def test_a_missing_library_is_refused(place, name):
    refused(place(versions={k: v for k, v in backend.RUNTIME.items() if k != name}), "runtime_missing")


@pytest.mark.parametrize("name", list(backend.RUNTIME))
def test_another_version_is_refused(place, name):
    refused(place(versions={**backend.RUNTIME, name: "2.12.1"}), "runtime_unsupported")
    assert "torch" not in sys.modules


@pytest.mark.parametrize("system, machine, mac, python, ok", [
    ("Darwin", "arm64", "15.6.1", (3, 12, 4), True), ("Darwin", "arm64", "14.0", (3, 12, 0), True), ("Darwin", "x86_64", "15.0", (3, 12, 4), False), ("Linux", "arm64", "", (3, 12, 4), False),
    ("Darwin", "arm64", "13.7", (3, 12, 4), False), ("Darwin", "arm64", "15.0", (3, 13, 0), False), ("Darwin", "arm64", "15.0", (3, 11, 9), False)])
def test_only_apple_silicon_with_the_right_python(monkeypatch, system, machine, mac, python, ok):
    monkeypatch.setattr(platform, "system", lambda: system)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    monkeypatch.setattr(platform, "mac_ver", lambda: (mac, ("", "", ""), machine))
    monkeypatch.setattr(backend, "PYTHON", (3, 12) if python[:2] == (3, 12) else (0, 0))
    monkeypatch.setattr(sys, "version_info", (*python, "final", 0))
    if ok:
        return backend._machine()
    with pytest.raises(worker.Problem, match="runtime_unsupported"):
        backend._machine()


@pytest.mark.parametrize("settings, code", [({"available": False}, "no_mps"), ({"built": False}, "no_mps"), ({"broken_import": True}, "runtime_unsupported")])
def test_without_the_graphics_chip_nothing_else_is_used(place, settings, code):
    refused(place(**settings), code)
    assert "transformers" not in sys.modules or not [e for e in events() if e.startswith(("load", "forward"))]


# --- loading

@pytest.mark.parametrize("key, kind", [("E", "load float32"), ("F", "load float16")])
def test_each_model_is_loaded_once_in_its_own_precision_then_moved_and_waited_for(place, key, kind):
    """The stand-in itself asserts: local files only, no code of the model's, safetensors, the folder."""
    said = answer(place(key, run={"threads": 3, "memory_cap_bytes": 4_000_000_000}))
    assert events()[:5] == ["limit 0.400", kind, "model to mps", "eval", "synchronize"]
    assert said["synthetic"] is False and said["about"]["precision"] == models.MODELS[key].precision and said["about"]["device"] == "mps" and state()["threads"] == 3


def test_the_limit_of_memory_is_never_more_than_apple_recommends(place):
    answer(place(run={"memory_cap_bytes": 50_000_000_000}))
    assert state()["fraction"] == 1.0


@pytest.mark.parametrize("settings, code", [
    *(({"told": {name: ["classifier.weight"]}}, "model_not_whole") for name in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs")),
    ({"class": "BertForSequenceClassification"}, "model_not_supported"), ({"labels": 2}, "model_not_supported"), ({"training": True}, "model_not_supported"),
    ({"always_fp32": True}, "wrong_precision_or_device"), ({"left_behind": 1}, "wrong_precision_or_device"), ({"left_behind": 2}, "wrong_precision_or_device"),
    ({"load": "memory"}, "out_of_memory"), ({"load": "raises"}, "load_failed"), ({"fast": False}, "tokenizer_unsupported"), ({"special": 2}, "tokenizer_unsupported"),
    ({"special": 0}, "tokenizer_unsupported")])
def test_a_model_that_is_not_exactly_the_right_one_scores_nothing(place, settings, code):
    refused(place("F", **settings), code)
    assert not [e for e in events() if e.startswith("forward")]


# --- tokens

def test_the_count_holds_question_text_and_all_special_tokens(place):
    for key, special in (("E", 3), ("F", 4)):
        assert backend.KNOWN[key].special == special
    said = answer(place("F", pairs=pairs_of("bir iki üç")))
    assert said["counters"]["input_tokens"] == len(QUESTION.split()) + 1 + 3 + 4 and events()[-3] == f"forward 1x{said['counters']['longest_input']}"


@pytest.mark.parametrize("words, cut", [(503, False), (504, True), (900, True)])
def test_the_limit_of_512_to_the_token(place, words, cut):
    """Question 5, title 1, special 3: 503 words of text are left."""
    said = answer(place(pairs=pairs_of(" ".join(["söz"] * words))))
    c = said["counters"]
    assert (c["longest_input"], c["truncated"]) == (512, int(cut)) and "forward 1x512" in events()


def test_question_and_title_stay_whole_and_the_matching_part_too(place, monkeypatch):
    seen, real = [], backend.Real.score
    monkeypatch.setattr(backend.Real, "score", lambda self, q, d: seen.append((q, d)) or real(self, q, d))
    body = " ".join(["söz"] * 600) + " KÖMÜR İŞÇİSİ ığdır"
    pair = {"ref": "c1", "title": "Çok özel İĞNE", "body": body, "match": [body.index("KÖMÜR"), len(body)]}
    answer(place(pairs=[pair]))
    (question, [document]), = seen
    assert question == QUESTION and document.startswith("Çok özel İĞNE\n") and document.endswith("KÖMÜR İŞÇİSİ ığdır")


def test_a_question_that_leaves_no_room_is_refused_and_not_cut(place):
    request = place()
    refused({**request, "question": "uzun " * 600}, "input_too_long")
    assert not [e for e in events() if e.startswith("forward")]


@pytest.mark.parametrize("title, body", [("", ""), ("Başlık", ""), ("", "metin"), ("“Ğ”—…", "‘İı’ %3,6 ▲\n\n\tşu"), ("aynı", "aynı " * 300)])
def test_odd_texts_are_scored_like_any_other(place, title, body):
    said = answer(place(pairs=pairs_of(body, title=title)))
    assert said["scores"] == [{"ref": "c1", "score": pytest.approx(expected(QUESTION, title, body))}]


@pytest.mark.parametrize("settings, code", [({"without": ["attention_mask"]}, "tokenizer_unsupported"), ({"without": ["input_ids"]}, "tokenizer_unsupported"),
                                            ({"type_ids": True}, "tokenizer_unsupported"), ({"grows": True}, "wrong_tokens")])
def test_a_tokenizer_with_other_parts_or_another_count_in_a_batch(place, settings, code):
    refused(place(**settings), code)
    assert not [e for e in events() if e.startswith("forward")]


def test_what_was_never_counted_is_not_scored(place):
    model = backend.load(place())
    with pytest.raises(worker.Problem, match="wrong_tokens"):
        model.score(QUESTION, ["Başlık\nkömür"])


# --- scores

def many(n):
    return [{"ref": f"c{i * 37 % n:04d}", "title": f"Başlık {i}", "body": " ".join(["kömür üretimi"] * (i % 3) + [f"söz{i}"] * (1 + i * 13 % 40)), "match": [0, 0]} for i in range(n)]


@pytest.mark.parametrize("key", ["E", "F"])
def test_265_texts_in_33_batches_of_8_and_one_of_1(place, key):
    pairs = many(265)
    said = answer(place(key, pairs=pairs))
    sizes = [int(re.match(r"forward (\d+)x", e)[1]) for e in events() if e.startswith("forward")]
    assert sizes == [8] * 33 + [1]
    assert [s["ref"] for s in said["scores"]] == [p["ref"] for p in pairs] and len({s["ref"] for s in said["scores"]}) == 265
    for s, p in zip(said["scores"], pairs):
        assert s["score"] == pytest.approx(expected(QUESTION, p["title"], p["body"]), abs=1e-12)


@pytest.mark.parametrize("n", [1, 7, 8, 9, 16, 17])
def test_a_last_batch_of_any_size(place, n):
    assert len(answer(place(pairs=many(n)))["scores"]) == n


def test_another_order_of_the_texts_gives_every_text_the_same_score(place):
    request, pairs = place(), many(50)
    one, two = ({s["ref"]: s["score"] for s in answer({**request, "pairs": order})["scores"]} for order in (pairs, pairs[::-1]))
    assert one == two and len(one) == 50


def test_the_more_relevant_text_scores_higher(place):
    yes, no = (s["score"] for s in answer(place())["scores"])
    assert yes > no


def test_finished_work_is_timed_not_ordered_work(place):
    answer(place())
    forward = next(i for i, e in enumerate(events()) if e.startswith("forward"))
    assert events()[forward + 1:] == ["synchronize", "copy to cpu"]


@pytest.mark.parametrize("fault, code", [
    *((f, "wrong_scores") for f in ("missing", "more", "two_labels", "flat", "nan", "inf", "minus_inf", "true", "other_precision", "other_device")),
    ("raises", "failed"), ("memory", "out_of_memory"), ("operation", "runtime_unsupported")])
@pytest.mark.parametrize("at", [1, 3])
def test_one_bad_batch_and_the_model_gives_nothing(place, fault, code, at):
    refused(place(pairs=many(30), fault=fault, at=at), code)
    assert len([e for e in events() if e.startswith("forward")]) == at                             # nothing after it is asked


# --- what is told of the machine

def test_memory_that_cannot_hold_the_graphics_chips_part_is_no_figure(place, monkeypatch):
    """Should the footprint be smaller than what Metal alone gave out, it does not count it; adding the two would count other parts twice."""
    model = backend.load(place())
    for footprint, driver, peak in (((5, 900), 900, 900), ((5, 900), 901, None), (None, 1, None)):
        monkeypatch.setattr(backend.resources, "footprint", lambda f=footprint: f)
        model.torch.mps.driver_allocated_memory = lambda d=driver: d
        about = model.about
        assert about["peak_memory_bytes"] == peak and about["resources"]["mps_driver_bytes"] == driver


def test_warm_is_the_same_model_again_and_its_time_stands_apart(place):
    request = place(pairs=many(20), run={"warm": True, "checks": [{"question": "Kahve neden arttı?", "pairs": pairs_of("Kahve arttı", "Çelik")}]})
    said = answer(request)
    assert [e for e in events() if e.startswith("load")] == ["load float32"]                       # loaded once
    forwards = [e for e in events() if e.startswith("forward")]
    assert len(forwards) == 3 + 3 + 1 and set(said["warm"]) == {"tokenize", "score", "scores_different", "largest_difference"}
    assert said["warm"]["scores_different"] == 0 and set(said["seconds"]) == {"load", "tokenize", "score"}
    (yes, no), = said["checks"]
    assert (yes["ref"], no["ref"]) == ("c1", "c2") and yes["score"] > no["score"]


def test_a_score_that_changes_with_its_neighbours_is_told(place):
    warm = answer(place(pairs=many(20), run={"warm": True}, shift=0.01))["warm"]
    assert warm["scores_different"] and warm["largest_difference"] >= 0.01


def test_without_being_asked_nothing_more_is_done(place):
    said = answer(place())
    assert "warm" not in said and "checks" not in said


def test_a_message_of_a_library_never_leaves():
    for error, code in ((RuntimeError("GİZLİMETİN"), "failed"), (RuntimeError("MPS backend out of memory GİZLİ"), "out_of_memory"), (MemoryError(), "out_of_memory"),
                        (NotImplementedError("x"), "runtime_unsupported"), (worker.Problem("wrong_scores"), "wrong_scores")):
        assert str(backend._named(error, "failed")) == code


def test_known_sizes_of_the_answer(place):
    about = answer(place())["about"]
    assert json.loads(json.dumps(about)) == about and set(about["resources"]) == set(models.RESOURCES)
