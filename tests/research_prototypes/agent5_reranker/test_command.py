"""The whole command on made-up posts, with a worker that makes its scores up. The record is written by Agent 5 itself (scripted model) and the marks by
the search trial's own tool, as in the tests of packages 1 and 2. No real post, no model, no network, nothing downloaded."""

import ast
import hashlib
import itertools
import json
import os
import random
import subprocess
import sys
from types import SimpleNamespace

import pytest

from research_prototypes.agent5_order import command as package2
from research_prototypes.agent5_order import orders
from research_prototypes.agent5_replay import inputs, replay
from research_prototypes.agent5_reranker import command, models, scores, texts
from research_prototypes.radar_search import trial
from shared import config
from shared import db as dbmod
from tests.interpretation.test_interpretation import plan, read
from tests.radar.helpers import article
from tests.research_prototypes.agent5_order.test_agent5_order import only_related
from tests.research_prototypes.agent5_replay.test_agent5_replay import LIMIT, QUESTION, SECRETS, World, mark, small, world  # noqa: F401 — fixtures
from research_prototypes.agent5_reranker.worker import backend, resources, worker
from tests.research_prototypes.agent5_reranker.fake_runtime import config_of
from tests.research_prototypes.agent5_reranker.fake_worker import install

FOLDER = config.ROOT / "research_prototypes" / "agent5_reranker"
METHODS = list("ABCDEF")


def arguments(world, folder, **changed):  # noqa: F811
    given = {"--db": world.copy, "--record": world.record, "--practice-dir": world.practice, "--out": folder,
             **{"--" + k.replace("_", "-"): v for k, v in changed.items()}}
    return [str(x) for pair in given.items() for x in pair]


def written(out):
    return "".join(p.read_text() for p in sorted(out.iterdir())) if out.is_dir() else ""


@pytest.fixture
def go(world, capsys):  # noqa: F811
    runs = itertools.count(1)

    def _go(settings=None, **changed):
        """(exit code, report or None, everything printed and written). `settings`: how the made-up worker behaves; None for no worker."""
        n = next(runs)
        out = world.files / f"rerank{n}"
        if settings is not None:
            changed["synthetic_worker"] = install(world.files / f"worker{n}.py", **settings)
        if "runtime" in changed:
            changed.setdefault("real_model", "E,F")                                                # since 7b-1 a real run has to be asked for by name
        code = command.main(arguments(world, out, **changed))
        said = capsys.readouterr()
        return code, json.loads((out / "report.json").read_text()) if out.is_dir() else None, said.out + said.err + written(out)
    return _go


@pytest.fixture
def order_report(world, capsys):  # noqa: F811
    def _make(name="order"):
        package2.main(arguments(world, world.files / name))
        capsys.readouterr()
        return world.files / name / "report.json"
    return _make


def nothing_compared(answer, words):
    code, done, said = answer
    assert (code, done["verdict"], done["results"], done["models"], done["recommended"]) == (3, "NOT MEASURABLE", None, None, "A")
    assert words in done["reason"] and "No model was compared" in said


# --- the way of a run

def test_six_orders_of_the_same_candidates(world, go):  # noqa: F811
    code, done, said = go({})
    r = done["results"]
    assert list(r["methods"]) == METHODS and {m["candidates"] for m in r["methods"].values()} == {20} == {r["candidates"]["posts"]}
    assert done["package_1"] == "PASS" and r["methods"]["A"]["first_posts"] == list(world.made.sifted)
    for key in "EF":
        m = done["models"][key]
        assert (m["ranking"], m["hardware"], m["eligible"], m["synthetic"], m["measured"]) == ("PASS", "NOT RUN", "NOT MEASURABLE", True, None)
        assert m["quality"] == r["methods"][key]["verdict"] and m["counters"]["documents"] == 20 and m["repeat"]["places_different"] == 0
        assert m["revision"] == models.MODELS[key].revision and m["about"] == {"versions": {"python": "3.0"}, "peak_memory_bytes": 1}
    assert (code, done["verdict"]) == (3, "NOT MEASURABLE") and "SYNTHETIC SCORES" in said


def test_the_four_orders_are_exactly_package_2s(go, order_report):
    report = order_report()
    old, done = json.loads(report.read_text()), go({}, order_report=report)[1]
    assert done["package_2"] == {"verdict": old["verdict"], "results_sha256": old["results_sha256"], "same_as_its_report": "PASS"}
    assert {m: done["results"]["methods"][m] for m in "ABCD"} == old["results"]["methods"]
    assert all(done["results"][k] == old["results"][k] for k in ("limit", "candidates", "related_not_found", "base_losses"))


def test_each_model_is_ordered_by_its_own_scores_alone(world, go):  # noqa: F811
    found = list(world.made.trail)
    up, down = {n: float(i) for i, n in enumerate(found)}, {n: float(-i) for i, n in enumerate(found)}
    r = go({"scores": {"E": up, "F": down}})[1]["results"]["methods"]
    assert r["E"]["first_posts"] == found[::-1][:LIMIT] and r["F"]["first_posts"] == found[:LIMIT]


def test_equal_scores_are_ordered_as_everywhere(world, go):  # noqa: F811
    days = {n: way["day"] for n, way in world.made.trail.items()}
    r = go({"scores": {k: dict.fromkeys(days, 0.5) for k in "EF"}})[1]["results"]
    newest = sorted(days, key=lambda n: (days[n], n), reverse=True)
    assert r["methods"]["E"]["first_posts"] == r["methods"]["F"]["first_posts"] == newest[:LIMIT]
    p = r["described"]["methods"]["E"]["pairwise"]
    assert p["equal_scores"] == p["pairs"] == 14 * 6


def test_a_perfect_synthetic_order_is_still_no_recommendation(world, go, order_report):  # noqa: F811
    only_related(world, set(list(world.made.trail)[-4:]))                                         # four posts that today's order leaves far behind
    best = {n: 1.0 for n in list(world.made.trail)[-4:]}
    code, done, said = go({"scores": {"E": best, "F": best}}, order_report=order_report())
    assert done["models"]["E"]["quality"] == "PASS" and done["results"]["described"]["methods"]["E"]["pairwise"]["percent"] == 100.0
    assert (code, done["verdict"], done["models"]["E"]["eligible"]) == (3, "NOT MEASURABLE", "NOT MEASURABLE")
    assert done["recommended"] == (json.loads((world.files / "order" / "report.json").read_text())["recommended"]) != "E" and "never count" in said


def test_open_answers_of_the_owner_stay_visible_and_change_no_verdict(go):
    done, said = go({})[1:]
    assert done["labels"] == {"status": "PROVISIONAL", "marked": 40, "owner_answers_open": 4} and "PROVISIONAL" in said


def test_two_runs_are_the_same_but_for_the_time(go):
    (_, one, _), (_, two, _) = go({}), go({})
    assert one["results_sha256"] == two["results_sha256"] and one.pop("runtime_seconds") and two.pop("runtime_seconds")
    assert one == two


# --- nothing is scored before everything fits

@pytest.fixture
def nobody_asked(monkeypatch):
    monkeypatch.setattr(models, "ask", lambda *a: pytest.fail("a model was asked"))


@pytest.mark.parametrize("edit, words", [
    (lambda d: d.update(matched=7), "not the recorded run"), (lambda d: d["calls"].pop(1), "contradicts itself"), (lambda d: d.pop("trail"), "`trail`")])
def test_without_a_passed_replay_nothing_is_scored(world, go, nobody_asked, edit, words):  # noqa: F811
    world.change(world.record, edit)
    nothing_compared(go({}), words)


@pytest.mark.parametrize("edit, words", [
    (lambda d: d.update(results_sha256="0" * 64), "do not fit its own checksum"), (lambda d: d["inputs_sha256"].update(record="0" * 64), "other inputs"),
    (lambda d: d.pop("results_sha256"), "holds no results"), (lambda d: d.update(results_sha256=None), "holds no results"),
    (lambda d: d["results"]["methods"]["A"].update(first_posts=[]), "do not fit its own checksum"), (lambda d: d["results"].update(more=1), "do not fit its own checksum"),
    (lambda d: d["results"]["methods"].pop("D"), "do not fit its own checksum"), (lambda d: d.update(results={}), "do not fit its own checksum"),
    (lambda d: d["results"].update(limit=float(d["results"]["limit"])), "do not fit its own checksum"),
    (lambda d: d.update(results=[]), "holds no results"), (lambda d: d.update(results=None), "holds no results"), (lambda d: d.pop("results"), "holds no results")])
def test_another_package_2_stops_it_before_any_score(world, go, order_report, nobody_asked, edit, words):  # noqa: F811
    report = order_report()
    world.change(report, edit)
    nothing_compared(go({}, order_report=report), words)


def test_a_report_with_other_results_and_a_checksum_that_fits_them_is_another_report(world, go, order_report, nobody_asked):  # noqa: F811
    def edit(d):
        d["results"]["methods"]["A"]["first_posts"] = []
        d["results_sha256"] = command._sha(d["results"])
    report = order_report()
    world.change(report, edit)
    nothing_compared(go({}, order_report=report), "does not give the results")


def test_an_order_of_package_2_that_differs_stops_it(go, monkeypatch, nobody_asked):
    real, turn = orders.one_search, itertools.count()
    monkeypatch.setattr(orders, "one_search", lambda archive, record: real(archive, record)[::1 if next(turn) % 2 else -1])
    nothing_compared(go({}), "another order")


def test_orders_made_here_must_be_those_of_package_2_before_anything_is_scored(go, monkeypatch, nobody_asked):
    """Package 2 has made its orders twice by then; the third time they come out otherwise."""
    real, calls = orders.rrf, []
    monkeypatch.setattr(orders, "rrf", lambda lists: calls.append(1) or {n: (-s if len(calls) > 4 else s) for n, s in real(lists).items()})
    nothing_compared(go({}), "came out differently")


@pytest.mark.parametrize("damage, words", [(lambda p: p[:-1], "1 missing"), (lambda p: [*p, 9999], "1 more"), (lambda p: [*p, p[0]], "1 repeated")])
def test_the_third_orders_must_hold_the_same_candidates_before_anything_is_scored(go, monkeypatch, nobody_asked, damage, words):
    """The fault stands behind the first places, where the results would not show it."""
    real, calls = orders.order, []
    monkeypatch.setattr(orders, "order", lambda method, *a: calls.append(1) or (damage(real(method, *a)) if len(calls) == 11 else real(method, *a)))
    nothing_compared(go({}), words)


def test_searches_that_give_other_posts_the_third_time_are_no_crash(go, monkeypatch, nobody_asked):
    real, calls = replay.search, []

    def search(*a):
        lists, days = real(*a)
        calls.append(1)
        return (lists[::-1], days) if len(calls) == 4 else (lists, days)                          # once in package 1, twice in package 2, then here
    monkeypatch.setattr(replay, "search", search)
    nothing_compared(go({}), "did not give the recorded posts")
    assert len(calls) == 4


def test_an_input_that_changed_before_the_scoring_is_seen_before_it(world, go, monkeypatch, nobody_asked):  # noqa: F811
    real = texts.references

    def references(posts):
        world.record.write_text(world.record.read_text() + " ")
        return real(posts)
    monkeypatch.setattr(texts, "references", references)
    nothing_compared(go({}), "changed while")


def test_package_2s_orders_are_looked_at_again_after_the_scoring(go, monkeypatch):
    real, calls = models.ask, []

    def ask(*a):
        calls.append(1)
        monkeypatch.setattr(orders, "TARGET", orders.TARGET / 2)                                  # what is counted after the scores is counted otherwise
        return real(*a)
    monkeypatch.setattr(models, "ask", ask)
    nothing_compared(go({}), "came out differently")
    assert len(calls) == 4


@pytest.mark.parametrize("which", ["record", "marks", "report"])
def test_an_input_that_changes_while_texts_are_scored(world, go, order_report, which):  # noqa: F811
    report = order_report()
    path = {"record": world.record, "marks": world.practice / "marks" / "china_coal.json", "report": report}[which]
    nothing_compared(go({"touch": str(path)}, order_report=report), "changed while")


def test_the_copy_itself_is_looked_at_again(world, go, monkeypatch):  # noqa: F811
    real = models.ask

    def ask(*a):
        with world.copy.open("ab") as file:
            file.write(b"\0")
        return real(*a)
    monkeypatch.setattr(models, "ask", ask)
    nothing_compared(go({}), "changed while")


# --- a worker that goes wrong

FAULTS = {"crash": "crashed", "garbage": "cannot be read", "nothing": "cannot be read", "cut": "cannot be read", "missing": "no score", "extra": "not given",
          "twice": "two scores", "instead": "two scores", "nan": "finite", "inf": "finite", "-inf": "finite", "huge": "finite", "true": "finite", "word": "finite",
          "null": "finite", "more": "form", "list": "form", "real": "does not say that it is synthetic", "silent": "does not say that it is synthetic",
          "other_model": "another model", "other_form": "another form", "no_counters": "another form", "fewer": "counters", "too_long": "counters",
          "own_error": "refused: unknown", "raises": "refused: failed", "network": "refused: network_refused",
          "balanced": "refused: wrong_scores"}


@pytest.mark.parametrize("fault", FAULTS)
def test_a_fault_of_one_model_leaves_no_half_order_and_the_other_model_alone(go, fault):
    code, done, said = go({"fault": fault, "only": "E"})
    e, f = done["models"]["E"], done["models"]["F"]
    assert (e["ranking"], e["quality"], e["eligible"]) == ("NOT MEASURABLE", "NOT RUN", "NOT MEASURABLE") and FAULTS[fault] in e["reason"]
    assert list(done["results"]["methods"]) == [*"ABCD", "F"] and f["ranking"] == "PASS" and code == 3
    assert not [s for s in SECRETS if s.casefold() in said.replace("china_coal", "").casefold()]


def test_a_worker_that_hangs_is_stopped(go, monkeypatch):
    monkeypatch.setattr(models, "TIMEOUT", 1)
    done = go({"fault": "sleep", "only": "F"})[1]
    assert "did not end in time" in done["models"]["F"]["reason"] and "F" not in done["results"]["methods"]


def test_what_a_library_prints_is_not_part_of_the_answer(go):
    done, said = go({"fault": "prints"})[1:]
    assert done["models"]["E"]["ranking"] == "PASS" and "GİZLİ" not in said


def test_two_runs_with_another_first_part_are_not_measurable(world, go):  # noqa: F811
    done = go({"fault": "flip", "only": "E", "state": str(world.files / "state")})[1]
    e = done["models"]["E"]
    assert "another order of the first 8" in e["reason"] and e["repeat"]["first_places_different"] and e["repeat"]["scores_different"] and "E" not in done["results"]["methods"]


def test_a_difference_behind_the_first_part_is_told_and_does_not_stop(world, go):  # noqa: F811
    e = go({"fault": "swap_late", "only": "E", "state": str(world.files / "state")})[1]["models"]["E"]
    assert e["ranking"] == "PASS" and (e["repeat"]["places_different"], e["repeat"]["first_places_different"], e["repeat"]["first_members_different"]) == (2, 0, 0)


def test_a_question_too_long_for_the_model_is_refused_not_cut(go):
    done = go({"words_as": 120})[1]
    assert done["models"]["E"]["reason"] == done["models"]["F"]["reason"] == "the worker refused: input_too_long"


def test_shortened_texts_are_counted(go):
    done = go({"words_as": 40})[1]
    c = done["models"]["E"]["counters"]
    assert 0 < c["truncated"] <= 20 and c["longest_input"] <= 512


# --- no model is there

def test_without_a_runtime_nothing_stands_in(go, nobody_asked):
    code, done, said = go()
    assert code == 3 and done["synthetic"] is False and list(done["results"]["methods"]) == list("ABCD") and "SYNTHETIC" not in said
    for m in done["models"].values():
        assert (m["ranking"], m["quality"], m["hardware"], m["eligible"]) == ("NOT MEASURABLE", "NOT RUN", "NOT RUN", "NOT MEASURABLE") and "no runtime" in m["reason"]


@pytest.fixture
def runtime(world, monkeypatch):  # noqa: F811
    """A folder as package 7b will make it, with small files in place of the real ones."""
    folder = world.files / "runtime"
    (folder / "env" / "bin").mkdir(parents=True)
    (folder / "env" / "bin" / "python").symlink_to(sys.executable)
    for key, model in list(models.MODELS.items()):
        place = folder / "models" / key
        place.mkdir(parents=True)
        for name in model.files:
            (place / name).write_bytes(f"{key} {name}".encode() if name != "config.json" else config_of(key))
        sums = {name: "sha256:" + hashlib.sha256((place / name).read_bytes()).hexdigest() if wanted.startswith("sha256") else
                "git:" + subprocess.run(["git", "hash-object", str(place / name)], capture_output=True, text=True, check=True).stdout.strip()
                for name, wanted in model.files.items()}
        monkeypatch.setitem(models.MODELS, key, models.Model(key, model.repository, model.revision, model.precision, model.device, sums))
    return folder


@pytest.fixture
def calm(monkeypatch):
    """These two tests are about answers, not about this machine: they must end alike where the system shows neither swap nor footprints. What the
    system really says is tested in test_watch.py."""
    monkeypatch.setattr(resources, "swap_used", lambda: 0)
    monkeypatch.setattr(resources, "footprint", lambda pid=None: (1, 1))


def test_with_the_right_files_but_no_libraries_the_real_worker_says_so(go, runtime, calm):
    """Until 7b-1 it said `backend_not_built`. This Python has neither torch nor transformers; on another machine than the Air's kind that is said first."""
    try:
        backend._machine()
        word = "runtime_missing"
    except worker.Problem as problem:
        word = problem.code
    code, done, _ = go(runtime=runtime)
    assert code == 3 and {m["reason"] for m in done["models"].values()} == {f"the worker refused: {word}"}


@pytest.mark.parametrize("damage, words", [
    (lambda f: (f / "model.safetensors").write_bytes(b"other"), "model.safetensors of the model is not the pinned file"),
    (lambda f: (f / "config.json").write_bytes(b"other"), "config.json of the model is not the pinned file"), (lambda f: (f / "tokenizer.json").unlink(), "1 missing, 0 more"),
    (lambda f: (f / "modeling.py").write_text("x"), "0 missing, 1 more"), (lambda f: (f / "pytorch_model.bin").write_text("x"), "0 missing, 1 more"),
    (lambda f: (f.rename(f.with_name(f.name + "-away"))), "the files of the model are not there"), (lambda f: (f.parents[1] / "env" / "bin" / "python").unlink(), "no Python of its own")])
def test_other_files_are_refused_before_anything_starts(go, runtime, nobody_asked, damage, words):
    damage(runtime / "models" / "E"), damage(runtime / "models" / "F") if "python" not in words.casefold() else None
    assert words in go(runtime=runtime)[1]["models"]["E"]["reason"]


def test_a_synthetic_worker_cannot_answer_for_a_real_model(world, go, runtime, calm, monkeypatch):  # noqa: F811
    monkeypatch.setattr(models, "WORKER", install(world.files / "posing.py"))
    done = go(runtime=runtime)[1]
    assert {m["reason"] for m in done["models"].values()} == {"the answer comes from a synthetic worker"}


@pytest.fixture
def as_if_real(world, runtime, monkeypatch):  # noqa: F811
    """How a real answer would be judged, tried with made-up scores and a made-up machine."""
    def _set(machine, **settings):
        script = install(world.files / "as_if_real.py", **settings)
        real = models.ask
        monkeypatch.setattr(models, "ask", lambda model, by, *a: real(model, models.Scorer(by.command, True, by.folder), *a))
        monkeypatch.setattr(models, "scorer", lambda model, *_: models.Scorer([sys.executable, "-I", str(script)], False, str(runtime / "models" / model.key)))
        monkeypatch.setattr(scores, "hardware", lambda measured: machine)
        return runtime
    return _set


@pytest.mark.parametrize("machine, good, verdict, code", [("PASS", True, "PASS", 0), ("FAIL", True, "FAIL", 1), ("PASS", False, "FAIL", 1),
                                                           ("NOT MEASURABLE", True, "NOT MEASURABLE", 3)])
def test_quality_and_machine_are_both_needed(world, go, order_report, as_if_real, machine, good, verdict, code):  # noqa: F811
    last = list(world.made.trail)[-6:]
    only_related(world, set(last))
    table = {n: 1.0 if good else -1.0 for n in last}
    done = (answer := go(runtime=as_if_real(machine, scores={"E": table, "F": table}), order_report=order_report()))[1]
    assert (answer[0], done["verdict"]) == (code, verdict) and done["package_2"]["verdict"] == "FAIL"
    assert done["models"]["E"]["quality"] == ("PASS" if good else "FAIL") and done["recommended"] == ("E" if verdict == "PASS" else "A")


def test_a_passed_model_without_package_2s_report_is_not_measurable(world, go, as_if_real):  # noqa: F811
    last = list(world.made.trail)[-6:]
    only_related(world, set(last))
    code, done, _ = go(runtime=as_if_real("PASS", scores={k: dict.fromkeys(last, 1.0) for k in "EF"}))
    assert (code, done["models"]["E"]["quality"], done["models"]["E"]["eligible"], done["recommended"]) == (3, "PASS", "NOT MEASURABLE", "A")


def test_what_is_not_measured_yet_is_no_pass_for_the_machine(go, as_if_real, monkeypatch):
    real = scores.hardware
    runtime = as_if_real("x")
    monkeypatch.setattr(scores, "hardware", real)
    m = go(runtime=runtime)[1]["models"]["E"]
    assert m["hardware"] == "NOT MEASURABLE" and m["measured"]["cold_seconds"] > 0 and m["measured"]["swap_before_bytes"] is None


# --- privacy

def test_the_worker_is_told_the_question_and_texts_and_nothing_else(world, go):  # noqa: F811
    spy = world.files / "spy.jsonl"
    go({"spy": str(spy)})
    asked = [json.loads(line) for line in spy.read_text().splitlines()]
    assert len(asked) == 4 and [a["model"]["key"] for a in asked] == ["E", "E", "F", "F"]                    # each model twice, each time anew
    posts = {p.title: p for p in trial.open_copy(world.copy).posts.values()}
    for a in asked:
        assert set(a) == {"protocol", "model", "folder", "max_tokens", "batch_size", "question", "pairs"} and a["question"] == QUESTION and a["folder"] is None
        assert all(set(p) == {"ref", "title", "body", "match"} and p["body"] in posts[p["title"]].text for p in a["pairs"]) and len(a["pairs"]) == 20
    said = json.dumps([{**a, "model": None} for a in asked], ensure_ascii=False)
    assert not [s for s in ("gizliadres", "http", "Copper", "gizlineden", "reader", "related", "kömür*", "2026-", "emtia") if s in said]
    assert [p["ref"] for p in asked[0]["pairs"]] == [p["ref"] for p in asked[1]["pairs"]]


def test_the_question_arrives_letter_for_letter(world, go):  # noqa: F811
    question = QUESTION + "  İIığ\n"
    for path, edit in ((world.record, lambda d: d.update(question=question)), (world.practice / "results.json", lambda d: d["results"]["china_coal"].update(question=question))):
        world.change(path, edit)
    spy = world.files / "spy.jsonl"
    go({"spy": str(spy)})
    assert json.loads(spy.read_text().splitlines()[0])["question"] == question


def test_the_worker_gets_nothing_of_our_environment(world, go, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPENAI_API_KEY", "GİZLİANAHTAR")
    seen, real = [], subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: seen.append(k) or real(*a, **k))
    go({})
    assert [k["env"] for k in seen] == [models.ENVIRONMENT] * 4 and models.ENVIRONMENT["HF_HUB_OFFLINE"] == "1" and "GİZLİANAHTAR" not in str(models.ENVIRONMENT)
    assert all(k["stderr"] == subprocess.DEVNULL for k in seen)


def test_nothing_private_comes_out_and_no_paid_model_is_asked(world, go, monkeypatch):  # noqa: F811
    from shared import ai
    from shared.radar import codex
    for module, name in ((ai, "call"), (codex, "run_process")):
        monkeypatch.setattr(module, name, lambda *a, **k: pytest.fail("a model was asked"))
    for settings, edit in (({}, lambda d: None), (None, lambda d: None), ({"fault": "crash"}, lambda d: None), ({}, lambda d: d.update(matched=7))):
        world.change(world.record, edit)
        said = go(settings)[2].replace("china_coal", "")
        assert not [s for s in (*SECRETS, str(world.files), "http", "c0001") if s.casefold() in said.casefold()]


def test_an_unforeseen_error_repeats_nothing(go, monkeypatch):
    def broken(*_):
        raise RuntimeError("GİZLİMETİN")
    monkeypatch.setattr(texts, "prepare", broken)
    code, done, said = go({})
    assert (code, done) == (3, None) and "RuntimeError" in said and "GİZLİ" not in said


def test_inputs_stay_as_they_are_and_only_the_report_is_new(world, go):  # noqa: F811
    look = lambda: {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in world.files.rglob("*") if p.is_file()}        # noqa: E731
    before, live = look(), config.db_path().read_bytes()
    go({})
    after = look()
    assert {p: after[p] for p in before} == before and {p.name for p in set(after) - set(before)} == {"report.json", "report.txt", "worker1.py"}
    assert config.db_path().read_bytes() == live
    out = world.files / "rerank1"
    assert out.stat().st_mode & 0o777 == 0o700 and {p.stat().st_mode & 0o777 for p in out.iterdir()} == {0o600}


def test_paths_are_refused_as_in_package_1_and_so_are_wrong_calls(world, go, runtime):  # noqa: F811
    worker = install(world.files / "w.py")
    for changed in ({"db": config.db_path()}, {"out": config.ROOT / "rerank-out"}, {"out": world.practice}, {"record": world.files / "none.json"},
                    {"order_report": world.files / "none.json"}, {"runtime": world.files / "none"}, {"synthetic_worker": world.files / "none.py"}, {"runtime": runtime, "out": runtime / "x"}):
        code, done, said = go(**changed)
        assert (code, done) == (2, None) and "Refused" in said
    assert go(runtime=runtime, synthetic_worker=worker)[0] == 2                                     # one of the two, never both
    assert command.main([]) == command.main(["--db", "x"]) == 2 and go(other="x")[0] == 2


# --- the code itself

def imported(path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield node.module or "."


def test_the_project_needs_no_model_library_and_the_worker_nothing_of_the_project():
    heavy = {"torch", "transformers", "tokenizers", "sentence_transformers", "onnxruntime", "mlx", "numpy", "huggingface_hub", "requests", "httpx", "urllib", "socket"}
    for path in FOLDER.rglob("*.py"):                                                              # backend.py runs in the worker's own environment (7b-1)
        assert heavy & {name.split(".")[0] for name in imported(path)} == ({"torch", "transformers"} if path.name == "backend.py" else set()), path.name
    beside = {".", "worker", "backend", "resources", "torch", "transformers"}
    for path in (FOLDER / "worker").rglob("*.py"):
        assert set(imported(path)) <= set(sys.stdlib_module_names) | {"__future__"} | beside, path.name
    assert not [p for p in FOLDER.rglob("*.py") if "fake" in p.read_text().casefold()]                # the stand-in lives with the tests
    for part in ("agents", "shared"):
        assert not [p for p in (config.ROOT / part).rglob("*.py") if "agent5_reranker" in p.read_text()]


def test_only_the_two_approved_models_with_pinned_files():
    assert {(k, m.repository, m.precision, m.device) for k, m in models.MODELS.items()} == {
        ("E", "ytu-ce-cosmos/modernbert-tr-reranker", "fp32", "mps"), ("F", "BAAI/bge-reranker-v2-m3", "fp16", "mps")}
    for m in models.MODELS.values():
        assert len(m.revision) == 40 and "model.safetensors" in m.files and all(len(v.split(":")[1]) == {"sha256": 64, "git": 40}[v.split(":")[0]] for v in m.files.values())
        assert not [name for name in m.files if name.endswith((".py", ".bin", ".pt", ".pkl"))]


def test_no_number_of_the_real_run_stands_in_the_code():
    said = "".join(p.read_text() for p in FOLDER.rglob("*.py"))
    assert not [n for n in ("1521", "4229", "4345", "4674", "5154", "2893", "4446", "4515", "5593", "ee6d8abe") if n in said]


# --- a case of the real size, through the command as a process of its own

@pytest.fixture
def large(db, tmp_path, monkeypatch):
    """300 posts, 265 of them found by ten searches: 48 related (8 of them by one search only), 34 unrelated, the rest without a mark. Short news, long
    bulletins with the matching line at their end, matches in the title alone, a post without text."""
    r = random.Random(5)
    stems = [f"konu{c}" for c in "abcdefghij"]
    filler = "Piyasalarda işlem hacmi düşük kaldı; yatırımcılar veriyi bekliyor. "
    related, unrelated = set(range(1, 49)), set(range(49, 83))
    for n in range(1, 301):
        by = [] if n > 265 else r.sample(stems, 1 if n <= 8 or n > 82 and r.random() < .7 else r.randint(2, 5))
        line = " ".join(f"{s} gelişmesi" * r.randint(1, 3) for s in by) + (" işaretli" if n <= 82 else "") + (" eskiden" if n <= 32 else "")
        body = "" if n == 265 else filler * r.choice((0, 1, 3, 40)) + line + ". " + filler * r.choice((0, 2, 20))
        title = f"Haber {' '.join(by) if n in (264, 265) else 'bülteni'} {n}"
        article(db, n, title=title, body=filler * 20 if n == 264 else body, published=f"2026-12-{1 + n % 28:02d}T09:00:00Z")
    files = tmp_path / "trials"
    files.mkdir()
    copy = files / "copy.sqlite"
    dbmod.copy_to(db, copy)
    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps([{"id": "china_coal", "group": "practice", "days": 60, "question": QUESTION, "searches": ["eskiden"], "forms": {},
                                      "wide": [{"search": "işaretli"}]}]), encoding="utf-8")
    monkeypatch.setattr(trial, "QUESTIONS", questions)
    monkeypatch.setattr(trial, "RANDOM_POSTS", 0)
    practice = files / "practice"
    trial.prepare(practice, "practice", copy, [])
    mark(practice, related=related, unsure=set(range(40, 47)))
    trial.check(practice)
    about = json.loads((practice / "results.json").read_text())["results"]["china_coal"]
    made = World(files, copy, files / "record.json", practice, (about["from"], about["to"]), monkeypatch)
    made.ask(plan=plan(*[[[f"{s}*"]] for s in stems[:5]]), more={"searches": [{"groups": [[f"{s}*"]]} for s in stems[5:]]}, read=read([]),
             sift=lambda p: {"posts": [{"n": x["n"], "related": "yes"} for x in p["posts"]]}, pick=lambda p: {"read": [x["n"] for x in p["posts"]][:10]})
    return SimpleNamespace(world=made, related=related, unrelated=unrelated)


def process(made, out, **changed):
    ended = subprocess.run([sys.executable, "-m", "research_prototypes.agent5_reranker", *arguments(made, out, **changed)], cwd=config.ROOT, env=dict(os.environ),
                           capture_output=True, text=True, timeout=120)
    return ended, json.loads((out / "report.json").read_text()) if out.is_dir() else None


def test_265_candidates_from_ten_searches(large):
    made = large.world
    assert len(made.made.searches) == 10 and len(made.made.trail) == 265 and len(made.made.sifted) == 100
    order = subprocess.run([sys.executable, "-m", "research_prototypes.agent5_order", *arguments(made, made.files / "order")], cwd=config.ROOT, capture_output=True,
                           text=True, timeout=120)
    assert order.returncode == 1                                                                   # no order of package 2 passes, as on the real question
    good, bad = {n: 1.0 + n / 1000 for n in large.related}, {n: -1.0 for n in large.related}
    worker = install(made.files / "worker.py", scores={"E": good, "F": bad})
    ended, done = process(made, made.files / "one", synthetic_worker=worker, order_report=made.files / "order" / "report.json")
    assert ended.returncode == 3 and ended.stderr == "" and done["package_2"]["same_as_its_report"] == "PASS"
    r, e, f = done["results"], done["models"]["E"], done["models"]["F"]
    assert r["candidates"] == {"posts": 265, "related": 48, "unrelated": 34, "unknown": 183} and {m["candidates"] for m in r["methods"].values()} == {265}
    assert (e["quality"], f["quality"], e["eligible"], done["recommended"], done["verdict"]) == ("PASS", "FAIL", "NOT MEASURABLE", "A", "NOT MEASURABLE")
    at = lambda key: [r["methods"][key]["recall_at"][d]["found"] for d in ("10", "20", "50")] + [r["methods"][key]["recall"]["found"]]      # noqa: E731
    assert at("E") == [10, 20, 48, 48] and at("F")[:3] == [0, 0, 0]
    d = r["described"]
    assert d["methods"]["E"]["pairwise"]["pairs"] == 48 * 34 and d["methods"]["E"]["pairwise"]["percent"] == 100.0 and d["methods"]["F"]["pairwise"]["percent"] == 0.0
    assert set(d["single_search_places"]) == {str(n) for n in range(1, 9)} and all(set(places) == set(METHODS) for places in d["single_search_places"].values())
    assert r["methods"]["E"]["losses_of_base"]["still_outside"] == [] and r["methods"]["E"]["found_by_old_search"] == {"posts": 32, "in_first": 32}
    t = done["texts"]["rules"]
    assert sum(t.values()) == 265 and t["no_text"] == 1 and t["title_only"] == 1 and t["best_search"] > 50 and t["whole_text"] > 50 and t["not_located"] == 0
    assert e["counters"]["documents"] == 265 and ended.stdout == (made.files / "one" / "report.txt").read_text()
    again = process(made, made.files / "two", synthetic_worker=worker, order_report=made.files / "order" / "report.json")[1]
    assert again["results_sha256"] == done["results_sha256"]


def test_265_candidates_without_a_model(large):
    ended, done = process(large.world, large.world.files / "one")
    assert ended.returncode == 3 and list(done["results"]["methods"]) == list("ABCD") and "no runtime was given" in ended.stdout


def test_the_measuring_questions_stay_closed(world, go):  # noqa: F811
    world.change(world.practice / "results.json", lambda d: d.update(group="measure"))
    nothing_compared(go({}), "not from the practice questions")
    assert inputs.QUESTION == "china_coal"
