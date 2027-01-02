"""The comparison of package 7a with the worker of the real models in place of the made-up one. The libraries are stand-ins, so no score here means anything."""

import dataclasses
import sys

import pytest

from research_prototypes.agent5_reranker import command, models, watch
from research_prototypes.agent5_reranker.worker import resources
from tests.research_prototypes.agent5_replay.test_agent5_replay import small, world  # noqa: F401
from tests.research_prototypes.agent5_reranker import fake_runtime
from tests.research_prototypes.agent5_reranker.test_command import arguments, go  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "darwin" or sys.version_info[:2] != (3, 12), reason="the worker runs on Apple silicon with Python 3.12 only")


@pytest.fixture
def real(go, world, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(resources, "swap_used", lambda: 100)

    def _real(asked="E,F", keys="EF", **settings):
        log = tmp_path / "log"
        code, done, said = go(runtime=fake_runtime.runtime(world.files / "runtime", monkeypatch, keys, log=str(log), **settings), real_model=asked)
        return code, done, said, log.read_text() if log.exists() else ""
    return _real


@pytest.mark.parametrize("key, other", [("E", "F"), ("F", "E")])
def test_one_model_alone_and_the_other_is_neither_needed_nor_judged(real, key, other):
    code, done, said, log = real(key, key)
    mine, left = done["models"][key], done["models"][other]
    assert (mine["ranking"], mine["synthetic"], mine["hardware"]) == ("PASS", False, "NOT MEASURABLE")
    assert (code, mine["quality"]) in ((1, "FAIL"), (3, "PASS"))                                      # the verdict is that of the one model asked for
    assert mine["measured"]["peak_memory_bytes"] > 0 and mine["measured"]["swap_before_bytes"] == mine["measured"]["swap_after_bytes"] == 100
    assert mine["measured"]["jobs_undisturbed"] is None and mine["eligible"] != "PASS"                # nobody has looked at the scheduled jobs
    assert (left["ranking"], left["eligible"]) == ("NOT RUN", "NOT RUN") and "not asked for" in left["reason"] and other not in done["results"]["methods"]
    assert "SYNTHETIC" not in said and log.count("load") == 2                                         # two processes, one model


def test_both_models_one_after_the_other_and_never_mixed(real):
    _, done, _, log = real()
    assert [line for line in log.splitlines() if line.startswith("load")] == ["load float32"] * 2 + ["load float16"] * 2
    assert {"E", "F"} < set(done["results"]["methods"]) and {m["precision"] for m in done["models"].values()} == {"fp32", "fp16"}


@pytest.mark.parametrize("changed", [{}, {"real_model": "G"}, {"real_model": "F,E"}, {"real_model": ""}])
def test_a_runtime_alone_does_not_run_a_model(go, world, monkeypatch, changed):  # noqa: F811
    monkeypatch.setattr(models, "ask", lambda *a, **k: pytest.fail("a model was asked"))
    folder = fake_runtime.runtime(world.files / "runtime", monkeypatch, "EF")
    assert command.main(arguments(world, world.files / "x", runtime=folder, **changed)) == 2 and not (world.files / "x").exists()


def test_the_intent_alone_or_with_the_made_up_worker_is_refused(go, monkeypatch):  # noqa: F811
    monkeypatch.setattr(models, "ask", lambda *a, **k: pytest.fail("a model was asked"))
    assert go(real_model="E")[0] == 2 and go({}, real_model="E")[0] == 2


def test_the_made_up_worker_never_reaches_the_real_one(go, monkeypatch):  # noqa: F811
    monkeypatch.setattr(watch, "run", lambda *a, **k: pytest.fail("the real path was taken"))
    done = go({})[1]
    assert all(m["synthetic"] and m["eligible"] != "PASS" for m in done["models"].values())


@pytest.mark.parametrize("fault", ["nan", "missing", "raises", "crash"])
def test_one_bad_batch_gives_no_ranking_at_all(real, fault):
    code, done, said, _ = real("E", "E", fault=fault)
    assert code == 3 and done["models"]["E"]["ranking"] == "NOT MEASURABLE" and "E" not in done["results"]["methods"] and "GİZLİ" not in said


def test_after_a_stop_the_next_model_is_not_started(real, monkeypatch):
    figures = iter([100, 100])
    monkeypatch.setattr(resources, "swap_used", lambda: next(figures, 101))
    code, done, _, log = real(fault="sleep")
    e, f = done["models"]["E"], done["models"]["F"]
    assert code == 3 and "swap grew" in e["reason"] and e["hardware"] == "FAIL" and "not started" in f["reason"] and "float16" not in log
    assert done["verdict"] != "PASS" and done["recommended"] in "ABCD"


def test_interrupted_there_is_no_report(go, world, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(resources, "swap_used", lambda: 100)

    def stop(pid=None):
        raise KeyboardInterrupt
    monkeypatch.setattr(resources, "footprint", stop)
    code, done, said = go(runtime=fake_runtime.runtime(world.files / "runtime", monkeypatch, "E", fault="sleep"), real_model="E")
    assert code == 3 and done is None and "Interrupted" in said


def test_a_model_that_ran_elsewhere_does_not_count(real, monkeypatch):
    """Should the worker say another device or precision than asked, its scores are not taken."""
    monkeypatch.setattr(models.watch, "run", _with(models.watch.run, '"device": "mps", "precision": "fp32", "resources"', '"device": "mps", "precision": "fp16", "resources"'))
    _, done, _, _ = real("E", "E")
    assert "another device or in another precision" in done["models"]["E"]["reason"]


def _with(run, old, new):
    def changed(*a):
        ended = run(*a)
        assert old.encode() in ended.out
        return dataclasses.replace(ended, out=ended.out.replace(old.encode(), new.encode()))
    return changed
