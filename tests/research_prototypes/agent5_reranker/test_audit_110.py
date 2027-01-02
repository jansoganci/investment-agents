"""The faults an independent audit found in package 7b-1 (on 434c6a0, 2027-01-02). Each was shown there first: the first four tests failed on that code.

What the system says is made up here and laid over real runs of the worker with stand-ins for the libraries."""

import dataclasses
import json
import sys

import pytest

from research_prototypes.agent5_reranker import benchmark, command, models, report, scores, watch
from research_prototypes.agent5_reranker.worker import resources
from tests.research_prototypes.agent5_replay.test_agent5_replay import small, world  # noqa: F401
from tests.research_prototypes.agent5_reranker import fake_runtime
from tests.research_prototypes.agent5_reranker.test_command import go  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "darwin" or sys.version_info[:2] != (3, 12), reason="the worker runs on Apple silicon with Python 3.12 only")


@pytest.fixture
def seen(monkeypatch):
    """`seen({...}, {...})`: what the watcher saw of the first process, of the second and so on. Returns how often a worker was started."""
    monkeypatch.setattr(resources, "swap_used", lambda: 100)
    real, started = watch.run, []

    def _seen(*processes):
        def run(*a):
            started.append(1)
            ended = real(*a)
            return dataclasses.replace(ended, **processes[min(len(started), len(processes)) - 1])
        monkeypatch.setattr(watch, "run", run)
        return started
    return _seen


@pytest.fixture
def machine(tmp_path, monkeypatch, capsys):
    """(exit code of the run, its report, exit code after the owner said that no job was disturbed)"""
    def _machine(**settings):
        out = tmp_path / "out"
        runtime = fake_runtime.runtime(tmp_path / "runtime", monkeypatch, "E", **settings)
        code = benchmark.main(["--runtime", str(runtime), "--real-model", "E", "--out", str(out), "--idle-seconds", "0"])
        done = json.loads((out / "report.json").read_text())
        return code, done, benchmark.main(["--report", str(out / "report.json"), "--jobs", "undisturbed"])
    return _machine


# --- as the audit ran them

def test_memory_seen_from_outside_counts(seen, machine):
    """2.5 GB from outside, some 20 MB by the worker's own word: PASS before."""
    seen({"peak": 2_500_000_000})
    assert machine()[2] == 1


def test_swap_that_grew_in_the_first_process_counts(seen, machine):
    """100 → 200, then 100 → 100: PASS before, because only the very first and the very last figure were looked at."""
    seen({"swap_after": 200}, {})
    assert machine()[2] == 1


def test_swap_that_is_unknown_after_the_first_process_is_no_pass(seen, machine):
    seen({"swap_after": None}, {})
    assert machine()[2] == 3


def test_a_report_without_an_experiment_is_no_pass(tmp_path, capsys):
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"outcome": "measured", "synthetic_texts": True,
                                  "measured": {"peak_memory_bytes": 7, "cold_seconds": 1, "swap_before_bytes": 0, "swap_after_bytes": 0}}))
    assert benchmark.main(["--report", str(report), "--jobs", "undisturbed"]) == 3 and "PASS" not in capsys.readouterr().out


# --- the same in the comparison command

@pytest.mark.parametrize("processes, hardware", [(({"peak": 2_500_000_000},), "FAIL"), (({}, {"peak": 2_500_000_000}), "FAIL"), (({"swap_after": 200}, {}), "FAIL"),
                                                 (({}, {"swap_after": 101}), "FAIL"), (({"swap_after": None}, {}), "NOT MEASURABLE")])
def test_the_comparison_looks_at_every_process_too(seen, go, world, monkeypatch, processes, hardware):  # noqa: F811
    seen(*processes)
    model = go(runtime=fake_runtime.runtime(world.files / "runtime", monkeypatch, "E"), real_model="E")[1]["models"]["E"]
    assert model["hardware"] == hardware and model["eligible"] != "PASS"


# --- memory: two views of one thing

OK = {"state": "ended", "seconds": 5.0, "own_seconds": 4.0, "outside_peak_bytes": 900, "own_peak_bytes": 1000, "swap_before_bytes": 100, "swap_after_bytes": 100, "swap_rise_bytes": 0}


def verdict(*changes, jobs=True):
    return scores.hardware({**scores.together([{**OK, **c} for c in changes]), "jobs_undisturbed": jobs})


def test_the_highest_peak_counts_and_nothing_is_added_up():
    assert scores.together([OK, {**OK, "outside_peak_bytes": 1100}])["peak_memory_bytes"] == 1100
    near = {"outside_peak_bytes": 1_999_999_999, "own_peak_bytes": 2_000_000_000}
    assert verdict(near, near) == "PASS"
    for name in near:
        assert verdict({}, {name: 2_000_000_001}) == verdict({name: 2_000_000_001}, {}) == "FAIL"


@pytest.mark.parametrize("missing", [None, 0, -1, True, "900", 9.5, float("nan")])
@pytest.mark.parametrize("name", ["outside_peak_bytes", "own_peak_bytes"])
def test_one_missing_peak_is_a_gap_unless_another_breaks_the_limit(name, missing):
    assert verdict({name: missing}, {}) == verdict({}, {name: missing}) == "NOT MEASURABLE"
    assert verdict({name: missing}, {"own_peak_bytes": 3_000_000_000}) == "FAIL"


def test_the_limit_and_the_stop_are_two_numbers(seen, machine):
    """Between 2 and 4 GB a model is measured to the end and fails; above 4 GB the next process is not started."""
    assert scores.MAX_MEMORY == 2_000_000_000 and watch.Limits.memory == 4_000_000_000
    started = seen({"peak": 3_900_000_000})
    code, done, _ = machine()
    assert (code, done["outcome"], len(started)) == (1, "measured", 2) and done["measured"]["peak_memory_bytes"] == 3_900_000_000


def test_above_the_stop_the_second_process_is_not_started(seen, machine):
    started = seen({"peak": 4_000_000_001})
    code, done, _ = machine()
    assert (code, done["outcome"], len(started)) == (1, "stopped", 1)


def test_the_report_shows_both_views_of_both_processes(seen, machine):
    seen({"peak": 1_500_000_000}, {"peak": 1_600_000_000})
    done = machine()[1]
    assert [p["outside_peak_bytes"] for p in done["processes"]] == [1_500_000_000, 1_600_000_000] and done["measured"]["peak_memory_bytes"] == 1_600_000_000
    for p in done["processes"]:
        assert set(p) == set(scores.PROCESS) and p["peak_bytes_apart"] == p["outside_peak_bytes"] - p["own_peak_bytes"] and 0 < p["seconds_apart"] == p["seconds"] - p["own_seconds"]


# --- swap: every figure in its order

@pytest.mark.parametrize("first, second, said", [
    ({}, {}, "PASS"), ({"swap_after_bytes": 101}, {}, "FAIL"), ({}, {"swap_after_bytes": 101}, "FAIL"), ({}, {"swap_before_bytes": 101, "swap_after_bytes": 101}, "FAIL"),
    ({"swap_rise_bytes": 1}, {}, "FAIL"), ({}, {"swap_rise_bytes": 1}, "FAIL"), ({"swap_after_bytes": 90}, {"swap_before_bytes": 95, "swap_after_bytes": 90}, "FAIL"),
    ({"swap_after_bytes": 90}, {"swap_before_bytes": 80, "swap_after_bytes": 70}, "PASS"), ({"swap_before_bytes": None}, {}, "NOT MEASURABLE"),
    ({"swap_after_bytes": None}, {}, "NOT MEASURABLE"), ({}, {"swap_before_bytes": None}, "NOT MEASURABLE"), ({}, {"swap_after_bytes": None}, "NOT MEASURABLE"),
    ({"swap_rise_bytes": None}, {}, "NOT MEASURABLE"), ({}, {"swap_rise_bytes": -1}, "NOT MEASURABLE"), ({"swap_after_bytes": None}, {"swap_after_bytes": 101}, "FAIL"),
    ({"swap_rise_bytes": None}, {"swap_rise_bytes": 5}, "FAIL"), ({"swap_after_bytes": True}, {}, "NOT MEASURABLE"), ({"swap_after_bytes": float("nan")}, {}, "NOT MEASURABLE")])
def test_every_step_of_swap(first, second, said):
    assert verdict(first, second) == said


@pytest.mark.parametrize("state", ["stopped", "crashed"])
def test_a_process_that_did_not_end_is_never_a_pass_but_can_fail(state):
    gone = {"state": state, "own_peak_bytes": None, "own_seconds": None}
    assert verdict(gone) == verdict({}, gone) == verdict({**gone, "seconds": 59.0}) == "NOT MEASURABLE"
    assert verdict({**gone, "seconds": 61.0}) == "FAIL" and verdict() == "NOT MEASURABLE"
    assert scores.together([{**OK, **gone}])["cold_seconds"] is None                                  # five seconds until it was stopped are no cold start


def figures(monkeypatch, *values):
    """The looks at swap, one after the other; the last one stays."""
    rest = list(values)
    monkeypatch.setattr(resources, "swap_used", lambda: rest.pop(0) if len(rest) > 1 else rest[0])


def watched(code="import time; time.sleep(.3)"):
    return watch.run([sys.executable, "-I", "-c", code], b"", {}, watch.Limits(seconds=20))


def test_growth_after_the_last_look_is_seen(monkeypatch):
    monkeypatch.setattr(watch, "EVERY", 5)                                                          # one look, then the end
    figures(monkeypatch, 100, 100, 130)
    ended = watched()
    assert (ended.code, ended.swap_after, ended.rise) == (0, 130, 30) and watch.trouble(ended.figures(), 10 ** 10) == "swap"


def test_growth_after_a_fall_is_growth(monkeypatch):
    """From 100 to 80 to 95: less than at the start, and still it grew."""
    monkeypatch.setattr(watch, "EVERY", 5)
    figures(monkeypatch, 100, 80, 95)
    assert watched().rise == 15
    figures(monkeypatch, 100, 80, 80)
    assert watched().rise == 0


def test_a_missed_look_at_swap_is_told(monkeypatch):
    monkeypatch.setattr(watch, "EVERY", 5)
    figures(monkeypatch, 100, None, 100)
    ended = watched()
    assert ended.rise is None and ended.swap_after == 100 and watch.trouble(ended.figures(), 10 ** 10) == "watching"
    figures(monkeypatch, 100, None, 101)
    assert watched().rise == 1                                                                      # what was seen counts, whatever was missed
    figures(monkeypatch, 100, 100, None)
    ended = watched()
    assert (ended.rise, ended.swap_after) == (None, None)


def test_swap_is_read_again_when_a_stopped_worker_is_gone(monkeypatch):
    monkeypatch.setattr(watch, "_end", lambda process, real=watch._end: (real(process), monkeypatch.setattr(resources, "swap_used", lambda: 170)))
    figures(monkeypatch, 100, 101)
    with pytest.raises(watch.Stopped) as error:
        watched("import time; time.sleep(30)")
    assert (error.value.ended.swap_after, error.value.ended.rise) == (170, 70)


@pytest.mark.parametrize("first, outcome, code", [({"swap_after": 200}, "swap grew", 1), ({"rise": 5}, "swap grew", 1), ({"swap_after": None}, "could not be watched", 3),
                                                  ({"rise": None}, "could not be watched", 3), ({"peak": None}, "could not be watched", 3)])
def test_after_trouble_in_the_first_process_there_is_no_second(seen, machine, first, outcome, code):
    started = seen(first, {})
    said, done, after = machine()
    assert (said, after, len(started), done["outcome"]) == (code, code, 1, "stopped") and outcome in done["reason"]


def test_growth_between_the_two_processes(seen, machine, monkeypatch):
    started, real = seen({}), models.ask

    def ask(*a):
        monkeypatch.setattr(resources, "swap_used", lambda: 100)
        said = real(*a)
        monkeypatch.setattr(resources, "swap_used", lambda: 140)
        return said
    monkeypatch.setattr(models, "ask", ask)
    code, done, _ = machine()
    assert (code, done["outcome"], len(started)) == (1, "stopped", 1) and [p["state"] for p in done["processes"]] == ["ended", "not started"]
    assert done["measured"]["swap_rise_bytes"] == 40


def test_growth_in_the_second_process_keeps_the_first_ones_figures(seen, machine):
    seen({}, {"swap_after": 101})
    code, done, _ = machine()
    assert code == 1 and len(done["processes"]) == 2 and done["measured"]["cold_seconds"] == done["processes"][0]["seconds"]


@pytest.mark.parametrize("settings", [{"fault": "crash"}, {"fault": "raises"}, {"load": "memory"}])
def test_a_failed_worker_does_not_hide_that_a_limit_was_broken(seen, machine, settings):
    seen({"peak": 2_500_000_000})
    code, done, after = machine(**settings)
    assert (code, done["outcome"], done["hardware"]) == (1, "worker", "FAIL") and done["processes"][0]["outside_peak_bytes"] == 2_500_000_000 and after == 3


def test_a_crash_does_not_hide_that_swap_grew(seen, machine):
    seen({"swap_after": 101})
    assert machine(fault="crash")[:2][1]["reason"] == "stopped: swap grew"


def test_the_next_model_is_not_started_when_swap_grew_in_between(seen, go, world, monkeypatch):  # noqa: F811
    started, real = seen({}), command._model

    def one(*a):
        done = real(*a)
        monkeypatch.setattr(resources, "swap_used", lambda: 101)
        return done
    monkeypatch.setattr(command, "_model", one)
    done = go(runtime=fake_runtime.runtime(world.files / "runtime", monkeypatch, "EF"), real_model="E,F")[1]["models"]
    assert len(started) == 2 and done["E"]["ranking"] == "PASS" and "swap grew" in done["F"]["reason"] and done["F"]["eligible"] != "PASS"


# --- the report

@pytest.fixture(scope="module")
def whole(tmp_path_factory):
    """The report of one run to the end."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(resources, "swap_used", lambda: 100)
        place = tmp_path_factory.mktemp("whole")
        assert benchmark.main(["--runtime", str(fake_runtime.runtime(place / "runtime", patch, "F")), "--real-model", "F", "--out", str(place / "out"), "--idle-seconds", "0"]) == 3
        return json.loads((place / "out" / "report.json").read_text())


@pytest.fixture
def owner(tmp_path, capsys):
    def _owner(done, jobs="undisturbed"):
        file = tmp_path / "edited.json"
        file.write_text(json.dumps(done))
        return benchmark.main(["--report", str(file), "--jobs", jobs])
    return _owner


def resealed(done):
    return report.sealed({k: v for k, v in done.items() if k != "report_sha256"})


def edited(done, path, value):
    """A copy with one value changed (or taken away with `...`), and a checksum that fits again: only the other rules can find it."""
    done = json.loads(json.dumps(done))
    part = done
    *way, last = path
    for step in way:
        part = part[step]
    if value is ...:
        part.pop(last)
    else:
        part[last] = value
    return resealed(done)


def test_a_whole_report_and_the_owners_word(whole, owner):
    assert owner(whole) == 0 and owner(whole, "disturbed") == 1 and resealed(whole) == whole and whole["schema"] == report.SCHEMA


def test_any_change_without_a_new_checksum_is_found(whole, owner, capsys):
    for name in whole:
        assert owner({**whole, name: "x"}) == 3 and owner({k: v for k, v in whole.items() if k != name}) == 3, name
    assert owner({**whole, "more": 1}) == 3 and "PASS" not in capsys.readouterr().out


def test_every_part_is_needed(whole, owner):
    for name in report.EMPTY:
        assert owner(edited(whole, [name], ...)) == 3, name
        if whole[name] is not None:
            assert owner(edited(whole, [name], None)) == 3 and owner(edited(whole, [name], [])) == 3, name
    assert owner(edited(whole, ["more"], 1)) == 3
    for name in scores.PROCESS:
        for n in (0, 1):
            assert owner(edited(whole, ["processes", n, name], ...)) == 3, name
    for name in report.SECONDS:
        assert owner(edited(whole, ["seconds", name], ...)) == 3, name


@pytest.mark.parametrize("path, value", [
    (["schema"], "agent5_reranker_benchmark.v0"), (["model", "key"], "E"), (["model", "key"], "G"), (["model", "revision"], "main"), (["model", "device"], "cpu"),
    (["model", "precision"], "fp32"), (["model", "repository"], "x/y"), (["setup", "candidates"], 10), (["setup", "batch_size"], 1), (["setup", "texts_sha256"], "0"),
    (["limits", "memory_bytes"], 10 ** 10), (["stops", "memory_bytes"], 10 ** 11), (["threads"], 64), (["idle_seconds"], True), (["jobs"], "undisturbed"),
    (["outcome"], "interrupted"), (["outcome"], "invalid"), (["outcome"], "stopped"), (["reason"], "x"), (["hardware"], "PASS"), (["synthetic_texts"], False),
    (["measured", "jobs_undisturbed"], True), (["measured", "cold_seconds"], 1.0), (["measured", "peak_memory_bytes"], 7), (["processes"], []),
    (["processes", 1, "state"], "stopped"), (["processes", 1, "swap_after_bytes"], None), (["processes", 0, "outside_peak_bytes"], 2_500_000_000),
    (["processes", 1, "seconds"], 1.0), (["counters", "documents"], 264), (["counters", "documents"], True), (["counters", "longest_input"], 513),
    (["repeat", "first_places_different"], 1), (["repeat", "first_places_different"], False), (["repeat", "scores_different"], "0"), (["seconds", "warm_score"], 0),
    (["seconds", "cold"], 1.0), (["about", "device"], "cpu"), (["about", "versions", "torch"], "2.13.0"), (["about", "versions"], ...), (["same_text", "texts"], 0),
    (["obvious_questions", "questions"], 1), (["published_example"], None), (["model_bytes"], 0)])
def test_a_report_that_does_not_fit_is_no_pass_even_with_a_fitting_checksum(whole, owner, path, value):
    assert owner(edited(whole, path, value)) == 3


@pytest.mark.parametrize("key, value, code", [("outside_peak_bytes", 2_500_000_000, 1), ("own_peak_bytes", 2_500_000_000, 1), ("swap_after_bytes", 101, 1),
                                              ("swap_rise_bytes", 1, 1), ("swap_rise_bytes", None, 3), ("own_peak_bytes", None, 3)])
def test_the_owners_word_does_not_hide_a_missing_or_broken_figure(whole, owner, key, value, code):
    """A whole and consistent report of a run that missed a limit, or a figure."""
    done = json.loads(json.dumps(whole))
    one = {**done["processes"][1], key: value}
    done["processes"][1] = scores.process(one, one["seconds"], one["own_seconds"], one["own_peak_bytes"])
    done["measured"] = scores.together(done["processes"])
    done["hardware"] = scores.hardware(done["measured"])
    assert owner(resealed(done)) == code


def test_a_stopped_run_keeps_its_fail_and_never_passes(seen, machine, owner):
    seen({}, {"swap_after": None})
    code, done, after = machine()
    assert (code, after, done["outcome"]) == (3, 3, "stopped")
    healthy = {**done, "measured": {"cold_seconds": 1.0, "peak_memory_bytes": 7, "swap_before_bytes": 0, "swap_after_bytes": 0, "swap_rise_bytes": 0, "jobs_undisturbed": None}}
    assert owner(resealed(healthy)) == 3 and owner(resealed(healthy), "disturbed") == 1


def test_a_report_that_cannot_be_read(tmp_path, capsys):
    file = tmp_path / "r.json"
    for content in ("", "[]", "null", "{", '{"schema": "' + report.SCHEMA + '"}', '{"schema": 1, "schema": 2}', '{"schema": "' + report.SCHEMA + '", "x": NaN}'):
        file.write_text(content)
        assert benchmark.main(["--report", str(file), "--jobs", "undisturbed"]) == 3 and "unforeseen" not in capsys.readouterr().out, content


# --- scores in a wrong order: what shows it and what does not

def test_what_shows_scores_in_a_wrong_order(seen, machine):
    """Each batch gives the right number of scores, but backwards. Nothing in an answer says so, and the run is not refused. In the test of the machine the
    described figures stand out; the comparison command has none of them."""
    seen({})
    done = machine(fault="backwards")[1]
    assert done["outcome"] == "measured" and done["repeat"]["scores_different"] == 0                  # both processes are wrong alike
    assert done["obvious_questions"]["right"] < done["obvious_questions"]["questions"]
    assert done["other_neighbours"]["scores_different"] > 100 and done["same_text"]["scored_differently"] > 0


def test_two_processes_that_counted_otherwise_are_no_experiment(seen, machine, monkeypatch):
    real, turn = models.ask, []

    def ask(*a):
        said, seconds = real(*a)
        turn.append(1)
        return ({**said, "counters": {**said["counters"], "input_tokens": said["counters"]["input_tokens"] + len(turn) - 1}}, seconds)
    seen({})
    monkeypatch.setattr(models, "ask", ask)
    code, done, after = machine()
    assert (code, after, done["outcome"]) == (3, 3, "invalid") and "other tokens" in done["reason"]


def test_a_broken_limit_is_kept_in_the_comparison_when_the_worker_fails(seen, go, world, monkeypatch):  # noqa: F811
    seen({"peak": 2_500_000_000})
    model = go(runtime=fake_runtime.runtime(world.files / "runtime", monkeypatch, "E", fault="raises"), real_model="E")[1]["models"]["E"]
    assert (model["hardware"], model["ranking"]) == ("FAIL", "NOT MEASURABLE") and model["processes"][0]["outside_peak_bytes"] == 2_500_000_000


def test_differences_in_a_report_must_be_the_real_ones(whole, owner):
    """One byte beside the real difference, which can be 0 itself: both views may meet the same highest figure."""
    for name in ("peak_bytes_apart", "seconds_apart"):
        for n in (0, 1):
            assert owner(edited(whole, ["processes", n, name], whole["processes"][n][name] + 1)) == 3
