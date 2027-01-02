"""The test of the machine as a command, on a throw-away environment with stand-ins for the libraries. Its figures are those of the stand-ins: they say nothing about
a model or about the Air."""

import ast
import itertools
import json
import os
import re
import signal
import subprocess
import sys
import time

import pytest

from research_prototypes.agent5_reranker import benchmark, models, samples, scores, watch
from research_prototypes.agent5_reranker.worker import resources
from shared import config
from tests.research_prototypes.agent5_reranker import fake_runtime

pytestmark = pytest.mark.skipif(sys.platform != "darwin" or sys.version_info[:2] != (3, 12), reason="the worker runs on Apple silicon with Python 3.12 only")


@pytest.fixture
def go(tmp_path, monkeypatch, capsys):
    """(exit code, report, everything printed and written)"""
    monkeypatch.setattr(resources, "swap_used", lambda: 100)
    runs = itertools.count(1)

    def _go(key="E", keys=None, runtime=None, idle=0, **settings):
        n = next(runs)
        folder, out = runtime or fake_runtime.runtime(tmp_path / f"runtime{n}", monkeypatch, keys or key, **settings), tmp_path / f"out{n}"
        code = benchmark.main(["--runtime", str(folder), "--real-model", key, "--out", str(out), "--idle-seconds", str(idle)])
        said = capsys.readouterr()
        text = "".join(p.read_text() for p in sorted(out.iterdir())) if out.is_dir() else ""
        return code, json.loads((out / "report.json").read_text()) if out.is_dir() else None, said.out + said.err + text
    return _go


# --- a run

@pytest.mark.parametrize("key", ["E", "F"])
def test_one_model_alone_from_start_to_report(go, key):
    """The other model is not installed and is not missed."""
    code, done, said = go(key)
    assert (code, done["outcome"], done["hardware"], done["jobs"]) == (3, "measured", "NOT MEASURABLE", "UNKNOWN") and done["model"]["key"] == key
    m, s, c = done["measured"], done["seconds"], done["counters"]
    assert m["cold_seconds"] == s["cold"] > s["load"] + s["tokenize"] + s["score"] and m["jobs_undisturbed"] is None and m["swap_before_bytes"] == m["swap_after_bytes"] == 100
    assert 1_000_000 < m["peak_memory_bytes"] < 500_000_000 and c["documents"] == 265 and c["batch_size"] == 8 and c["longest_input"] <= 512
    assert s["load"] >= s["import"] + s["read_model"] + s["to_device"] - 0.01 and s["warm_score"] > 0 and s["second_process"] > 0
    assert done["repeat"]["scores_different"] == 0 == done["same_text"]["scored_differently"] and done["obvious_questions"]["questions"] == 5
    assert (done["published_example"] is None) == (key == "E") and done["about"]["versions"]["torch"] == "2.14.1"
    assert done["model_bytes"] == sum(len(f"{key} {name}") for name in models.MODELS[key].files if name != "config.json") + len(fake_runtime.config_of(key))
    assert "Made-up texts only" in said and "Unknown here" in said


def test_cold_and_warm_are_two_things(go, tmp_path):
    """First process: load and work once. Second: load, the same work, the same again with the loaded model, then the questions."""
    log = tmp_path / "log"
    go(log=str(log))
    parts = log.read_text().split("load float32\n")[1:]
    batches = [len(re.findall(r"^forward", part, re.M)) for part in parts]
    assert batches == [34, 34 + 34 + 5]


def test_the_owners_word_is_needed_for_a_pass(go, tmp_path, capsys):
    go()
    report = tmp_path / "out1" / "report.json"
    before = report.read_bytes()
    assert benchmark.main(["--report", str(report), "--jobs", "undisturbed"]) == 0 and "Hardware PASS" in capsys.readouterr().out
    assert benchmark.main(["--report", str(report), "--jobs", "disturbed"]) == 1 and "Hardware FAIL" in capsys.readouterr().out
    assert report.read_bytes() == before


@pytest.mark.parametrize("edit", [{"measured": None}, {"measured": []}, {"outcome": "interrupted"}, {"outcome": "invalid"}, {"synthetic_texts": False}])
def test_the_owners_word_cannot_make_a_measurement(go, tmp_path, capsys, edit):
    done = go()[1]
    report = tmp_path / "edited.json"
    report.write_text(json.dumps({**done, **edit}))
    assert benchmark.main(["--report", str(report), "--jobs", "undisturbed"]) == 3 and "PASS" not in capsys.readouterr().out


def test_the_owners_word_does_not_hide_a_missing_or_broken_figure(go, tmp_path, capsys):
    done = go()[1]
    for figures, code in (({"peak_memory_bytes": None}, 3), ({"swap_after_bytes": 101}, 1), ({"cold_seconds": 60.5}, 1), ({"cold_seconds": "1"}, 3)):
        report = tmp_path / "edited.json"
        report.write_text(json.dumps({**done, "measured": {**done["measured"], **figures}}))
        assert benchmark.main(["--report", str(report), "--jobs", "undisturbed"]) == code


# --- what can go wrong, each with its own word

@pytest.mark.parametrize("settings, outcome, words", [
    ({"available": False}, "runtime", "no_mps"), ({"broken_import": True}, "runtime", "runtime_unsupported"), ({"load": "raises"}, "worker", "load_failed"),
    ({"load": "memory"}, "worker", "out_of_memory"), ({"fault": "raises"}, "worker", "failed"), ({"fault": "nan", "at": 34}, "worker", "wrong_scores"),
    ({"fault": "missing", "at": 34}, "worker", "wrong_scores"), ({"fault": "crash", "at": 20}, "worker", "crashed"), ({"fault": "network"}, "worker", "network_refused"),
    ({"told": {"missing_keys": ["x"]}}, "worker", "model_not_whole")])
def test_a_failure_has_its_own_name_and_no_figures(go, settings, outcome, words):
    code, done, said = go(**settings)
    assert (code, done["outcome"], done["hardware"], done["measured"]) == (3, outcome, "NOT MEASURABLE", None) and words in done["reason"]
    assert "GİZLİ" not in said


def test_what_a_library_prints_is_lost(go):
    code, done, said = go(fault="prints")
    assert done["outcome"] == "measured" and "GİZLİ" not in said


def test_missing_or_other_files_stop_it_before_anything_runs(go, tmp_path, monkeypatch):
    monkeypatch.setattr(models, "ask", lambda *a: pytest.fail("a model was asked"))
    folder = fake_runtime.runtime(tmp_path / "r", monkeypatch, "E")
    code, done, _ = go("F", runtime=folder)
    assert (code, done["outcome"], done["hardware"]) == (3, "files", "NOT RUN") and "not there" in done["reason"]
    (folder / "models" / "E" / "model.safetensors").write_bytes(b"other")
    assert "not the pinned file" in go("E", runtime=folder)[1]["reason"]


@pytest.mark.parametrize("what", ["file", "folder", "models"])
def test_links_among_the_files_are_refused(go, tmp_path, monkeypatch, what):
    monkeypatch.setattr(models, "ask", lambda *a: pytest.fail("a model was asked"))
    folder = fake_runtime.runtime(tmp_path / "r", monkeypatch, "E")
    path = {"file": folder / "models" / "E" / "config.json", "folder": folder / "models" / "E", "models": folder / "models"}[what]
    path.rename(tmp_path / "elsewhere")
    path.symlink_to(tmp_path / "elsewhere")
    done = go("E", runtime=folder)[1]
    assert done["outcome"] == "files" and "link" in done["reason"]


def test_two_processes_with_another_order_are_no_measurement(go, monkeypatch):
    real, turn = models.ask, itertools.count()

    def ask(*a):
        said, seconds = real(*a)
        if next(turn):
            for row in said["scores"]:
                row["score"] = -row["score"]
        return said, seconds
    monkeypatch.setattr(models, "ask", ask)
    code, done, _ = go()
    assert (code, done["outcome"], done["measured"]) == (3, "invalid", None) and "another order" in done["reason"]


def test_swap_that_grows_before_anything_is_started(go, monkeypatch):
    figures = itertools.count(100)
    monkeypatch.setattr(resources, "swap_used", lambda: next(figures))
    monkeypatch.setattr(models, "ask", lambda *a: pytest.fail("a model was asked"))
    done = go(idle=1)[1]
    assert done["outcome"] == "invalid" and "not quiet" in done["reason"] and done["hardware"] == "NOT MEASURABLE"


def test_swap_that_grows_meanwhile_stops_it_and_fails(go, monkeypatch):
    figures = iter([100, 100, 100, 101])
    monkeypatch.setattr(resources, "swap_used", lambda: next(figures, 101))
    code, done, _ = go(fault="sleep")
    assert (code, done["outcome"], done["hardware"]) == (1, "stopped", "FAIL") and "swap grew" in done["reason"]


def test_too_much_memory_stops_it_and_fails(go, monkeypatch):
    """Its own limit of memory is above the accepted one, so what is stopped there has surely missed it."""
    monkeypatch.setattr(watch, "EVERY", 0.05)
    monkeypatch.setattr(scores, "MAX_MEMORY", 100_000_000)
    monkeypatch.setitem(benchmark.NUMBERS, "--stop-memory", (1, 10 ** 10, 150_000_000))
    code, done, _ = go(fault="swallow", bytes=250_000_000)
    assert (code, done["outcome"], done["hardware"]) == (1, "stopped", "FAIL") and done["measured"]["peak_memory_bytes"] > 150_000_000 and done["measured"]["cold_seconds"] is None


def test_too_much_time_stops_it_and_fails(go, monkeypatch):
    monkeypatch.setattr(scores, "MAX_SECONDS", 1)
    monkeypatch.setitem(benchmark.NUMBERS, "--stop-seconds", (1, 600, 2))
    code, done, _ = go(fault="sleep")
    assert (code, done["outcome"], done["hardware"]) == (1, "stopped", "FAIL") and done["measured"]["cold_seconds"] > 2


def test_every_stop_lies_above_its_target():
    """Otherwise a model could be stopped without having missed anything."""
    assert benchmark.NUMBERS["--stop-memory"][0] >= scores.MAX_MEMORY and benchmark.NUMBERS["--stop-seconds"][0] >= scores.MAX_SECONDS
    assert watch.Limits.memory > scores.MAX_MEMORY and watch.Limits.seconds > scores.MAX_SECONDS


def test_an_interruption_is_no_verdict_and_leaves_no_process(go, tmp_path, monkeypatch):
    log = tmp_path / "log"
    real = resources.footprint

    def look(pid=None):
        if log.exists() and "forward" in log.read_text():
            os.kill(os.getpid(), signal.SIGINT)
        return real(pid)
    monkeypatch.setattr(resources, "footprint", look)
    code, done, _ = go(fault="sleep", log=str(log))
    assert (code, done["outcome"], done["hardware"]) == (3, "interrupted", "NOT MEASURABLE")
    time.sleep(0.2)
    assert str(tmp_path) not in subprocess.run(["/bin/ps", "-axo", "command"], capture_output=True, text=True).stdout


def test_only_one_run_at_a_time(go, tmp_path, monkeypatch):
    import fcntl
    folder = fake_runtime.runtime(tmp_path / "r", monkeypatch, "E")
    held = os.open(folder / "models", os.O_RDONLY)
    fcntl.flock(held, fcntl.LOCK_EX)
    try:
        assert "another run" in go("E", runtime=folder)[1]["reason"]
    finally:
        os.close(held)
    assert go("E", runtime=folder)[1]["outcome"] == "measured"


# --- the call

def test_wrong_calls_start_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(models, "ask", lambda *a: pytest.fail("a model was asked"))
    runtime = tmp_path / "r"
    runtime.mkdir()
    good = {"--runtime": runtime, "--real-model": "E", "--out": tmp_path / "out"}
    for changed in ({"--real-model": "E,F"}, {"--real-model": "G"}, {"--threads": 0}, {"--threads": 9}, {"--stop-seconds": 601}, {"--stop-seconds": "inf"}, {"--stop-memory": 0},
                    {"--stop-memory": "-1"}, {"--stop-memory": 9 * 10 ** 9}, {"--idle-seconds": "x"}, {"--db": "x"}, {"--jobs": "undisturbed"}, {"--runtime": tmp_path / "none"},
                    {"--out": runtime / "out"}, {"--out": config.ROOT / "out"}, {"--out": runtime}):
        assert benchmark.main([str(x) for pair in {**good, **changed}.items() for x in pair]) == 2, changed
    for missing in good:
        assert benchmark.main([str(x) for k, v in good.items() if k != missing for x in (k, v)]) == 2
    assert benchmark.main([]) == benchmark.main(["--report", "x", "--jobs", "perhaps"]) == benchmark.main(["--report", str(tmp_path / "no"), "--jobs", "disturbed"]) == 2
    assert not (tmp_path / "out").exists()


def test_it_runs_without_any_archive_and_writes_only_its_report(tmp_path, monkeypatch):
    """As a process of its own, with an empty data folder and no environment of ours."""
    folder = fake_runtime.runtime(tmp_path / "r", monkeypatch, "E")
    data = tmp_path / "data"
    data.mkdir()
    before = {p: p.stat().st_mtime_ns for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    sums = {name: wanted for name, wanted in models.MODELS["E"].files.items()}
    swaps = "from research_prototypes.agent5_reranker.worker import resources; resources.swap_used = lambda: 100; "
    code = (f"import sys; {swaps}from research_prototypes.agent5_reranker import benchmark, models; m = models.MODELS['E']; "
            f"models.MODELS['E'] = models.Model('E', m.repository, m.revision, m.precision, m.device, {sums!r}); sys.exit(benchmark.main(sys.argv[1:]))")
    ended = subprocess.run([sys.executable, "-c", code, "--runtime", folder, "--real-model", "E", "--out", tmp_path / "out", "--idle-seconds", "0"], cwd=config.ROOT,
                           env={"PATH": "/usr/bin:/bin", "DATA_DIR": str(data)}, capture_output=True, text=True, timeout=120)
    assert ended.returncode == 3 and ended.stderr == "" and "hardware NOT MEASURABLE" in ended.stdout
    assert not list(data.iterdir()) and {p.name for p in (tmp_path / "out").iterdir()} == {"report.json", "report.txt"}
    assert {p: p.stat().st_mtime_ns for p in before} == before and (tmp_path / "out").stat().st_mode & 0o777 == 0o700


def test_no_text_stands_in_the_report(go):
    said = go("F")[2].casefold()
    assert not [w for w in ("kömür", "kahve", "panda", "bülten", "xk", "madeni") if w in said] and "/private" not in said


# --- the made-up news

def test_the_made_up_news_is_the_same_every_time_and_has_every_form():
    (pairs, alike), again = samples.candidates(), samples.candidates()
    assert (pairs, alike) == again and len(pairs) == len({p["ref"] for p in pairs}) == 265
    by = {p["ref"]: p for p in pairs}
    assert len(alike) == samples.ALIKE and all(len(g) == 3 and len({(by[n]["title"], by[n]["body"]) for n in g}) == 1 for g in alike)
    lengths = sorted(len(p["body"]) for p in pairs)
    assert lengths[0] == 0 and lengths[-1] == 900 and len(set(lengths)) > 20 and sum(900 >= n > 800 for n in lengths) > 50
    assert any(not p["title"] for p in pairs) and all(c in "".join(p["body"] for p in pairs) for c in "çğıöşüÇİŞ%▲")
    for p in pairs:
        start, end = p["match"]
        assert 0 <= start <= end <= len(p["body"]) and (start == end or p["body"][start:end] in samples.COAL)
    assert any(p["match"][0] > 700 for p in pairs)                                                  # the matter stands at the end of a bulletin


def test_the_obvious_questions_do_not_give_their_answer_away():
    asked, related = samples.checks("F")
    assert len(asked) == len(samples.CHECKS) + 1 == len(related) + 1 and len(samples.checks("E")[0]) == len(samples.CHECKS)
    for part, yes in zip(asked, related):
        refs = [p["ref"] for p in part["pairs"]]
        assert yes < set(refs) and refs[0] not in yes


# --- the code itself

def test_only_the_backend_knows_the_libraries_and_only_inside_a_function():
    for path in (models.WORKER.parents[1]).rglob("*.py"):
        tree = ast.parse(path.read_text())
        found = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) and {a.name.split(".")[0] for a in n.names} | {(getattr(n, "module", "") or "").split(".")[0]}
                 & {"torch", "transformers"} and ({a.name for a in n.names} & {"torch"} or getattr(n, "module", "") == "transformers")]
        assert bool(found) == (path.name == "backend.py") and not set(found) & set(tree.body)
    said = "".join(p.read_text() for p in models.WORKER.parents[1].rglob("*.py"))
    assert "WATERMARK" not in said and '"cpu"' in said and "trust_remote_code\": True" not in said and "pip install" not in said


def test_importing_the_tools_loads_no_library():
    code = "import sys; from research_prototypes.agent5_reranker import benchmark, command; print(sorted({'torch', 'transformers', 'numpy'} & set(sys.modules)))"
    assert subprocess.run([sys.executable, "-c", code], cwd=config.ROOT, capture_output=True, text=True, check=True).stdout.strip() in ("[]", "['numpy']")


def test_the_projects_own_packages_stay_as_they_are():
    said = (config.ROOT / "pyproject.toml").read_text()
    assert not [name for name in ("torch", "transformers", "safetensors", "tokenizers") if name in said]
