"""Watching and stopping the worker, with small processes of our own. Swap is never really made to grow: what the system says is made up."""

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from research_prototypes.agent5_reranker import scores, watch
from research_prototypes.agent5_reranker.worker import resources

mac = pytest.mark.skipif(sys.platform != "darwin", reason="reads what macOS says of a process")
ECHO = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """This Mac's own swap may move while the tests run."""
    monkeypatch.setattr(resources, "swap_used", lambda: 100)
    monkeypatch.setattr(watch, "EVERY", 0.05)


def run(code, data=b"", **limits):
    return watch.run([sys.executable, "-I", "-c", code], data, {"PATH": "/usr/bin:/bin"}, watch.Limits(**{"seconds": 20, **limits}))


def stopped(kind, code="import time; time.sleep(60)", **limits):
    started = time.monotonic()
    with pytest.raises(watch.Stopped) as error:
        run(code, **limits)
    assert error.value.kind == kind and watch.STOPS[kind] in str(error.value) and time.monotonic() - started < 15
    return error.value


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


# --- what the system says

@mac
def test_the_footprint_is_what_the_system_itself_prints():
    """`/usr/bin/time -l` prints bytes; the two must be one figure, not one thousand times another."""
    code = f"import sys; sys.path.insert(0, {str(Path(resources.__file__).parent)!r}); import resources; held = b'1' * 120_000_000; print(resources.footprint()[1])"
    ended = subprocess.run(["/usr/bin/time", "-l", sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True)
    shown = next(int(line.split()[0]) for line in ended.stderr.splitlines() if "peak memory footprint" in line)
    assert 120_000_000 < int(ended.stdout) <= shown < int(ended.stdout) * 1.05


@mac
def test_freed_memory_stays_in_the_highest_figure_and_another_process_can_be_looked_at():
    child = subprocess.Popen([sys.executable, "-I", "-c", "import mmap, time; held = mmap.mmap(-1, 150_000_000); held.write(b'1' * 150_000_000); held.close(); "
                              "print(1, flush=True); time.sleep(30)"], stdout=subprocess.PIPE)
    try:
        child.stdout.readline()
        now, highest = resources.footprint(child.pid)
        assert highest > 150_000_000 and now < highest - 100_000_000
    finally:
        child.kill(), child.wait(), child.stdout.close()
    assert resources.footprint(child.pid) is None


def test_resident_size_is_in_bytes_here_and_made_bytes_elsewhere(monkeypatch):
    usage = type("Usage", (), {"ru_maxrss": 5000})
    monkeypatch.setattr(resources.resource, "getrusage", lambda who: usage)
    monkeypatch.setattr(resources.sys, "platform", "darwin")
    assert resources.resident_peak() == 5000
    monkeypatch.setattr(resources.sys, "platform", "linux")
    assert resources.resident_peak() == 5000 * 1024 and resources.footprint() is None


@mac
def test_swap_is_a_whole_number_of_bytes(monkeypatch):
    monkeypatch.undo()
    shown = subprocess.run(["/usr/sbin/sysctl", "-n", "vm.swapusage"], capture_output=True, text=True, check=True).stdout
    used, here = float(shown.split("used = ")[1].split("M")[0]) * 1024 ** 2, resources.swap_used()
    assert isinstance(here, int) and abs(here - used) < 50 * 1024 ** 2


def test_on_another_system_there_is_no_figure_and_so_no_run(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(resources.sys, "platform", "linux")
    assert resources.swap_used() is None and resources.footprint() is None
    stopped("watching")


# --- a run

def test_a_large_request_goes_in_and_comes_out_whole():
    data = os.urandom(3_000_000)
    ended = run("import sys, time; d = sys.stdin.buffer.read(1000); time.sleep(.3); sys.stdout.buffer.write(d + sys.stdin.buffer.read())", data)
    assert ended.out == data and ended.code == 0 and ended.seconds >= 0.3 and (ended.swap_before, ended.swap_after) == (100, 100)


def test_a_crash_is_a_code_and_not_a_stop():
    assert run("import os; os._exit(9)", b"x" * 200_000).code == 9


@mac
def test_too_much_memory_stops_it():
    error = stopped("memory", "held = b'1' * 200_000_000\nimport time; time.sleep(60)", memory=100_000_000)
    assert error.ended.peak > 100_000_000 and error.measured()["cold_seconds"] is None


def test_too_much_time_stops_it_and_is_the_only_stop_that_knows_the_time():
    error = stopped("time", seconds=0.3)
    assert error.measured()["cold_seconds"] >= 0.3
    assert scores.hardware({**error.measured(), "cold_seconds": 300.1}) == "FAIL"


def test_growing_swap_stops_it_at_once(monkeypatch):
    figures = iter([100, 100, 90, 101])
    monkeypatch.setattr(resources, "swap_used", lambda: next(figures, 101))
    error = stopped("swap")
    assert (error.ended.swap_before, error.ended.swap_after) == (100, 101) and scores.hardware(error.measured()) == "FAIL"


@pytest.mark.parametrize("name", ["swap_used", "footprint"])
def test_when_nothing_can_be_seen_any_more_it_stops(monkeypatch, name):
    looks = []
    monkeypatch.setattr(resources, "footprint", lambda pid=None: (1, 1))
    monkeypatch.setattr(resources, name, lambda *_: looks.append(1) or (100 if name == "swap_used" and len(looks) == 1 else None))
    error = stopped("watching")
    assert scores.hardware(error.measured()) == "NOT MEASURABLE" and len(looks) >= watch.BLIND


def test_one_look_that_fails_is_not_yet_a_reason(monkeypatch):
    figures = iter([(1, 1), None, None, (1, 1), None, None, None, (1, 1)])
    monkeypatch.setattr(resources, "footprint", lambda pid=None: next(figures, (1, 1)))
    assert run("import time; time.sleep(.8)").code == 0


def test_without_swap_figures_nothing_is_started(monkeypatch):
    monkeypatch.setattr(resources, "swap_used", lambda: None)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("started"))
    stopped("watching")


# --- nothing stays behind

CHILDREN = ("import os, signal, subprocess, sys, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "child = subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(60)'])\n"
            "open({path!r}, 'w').write(f'{{os.getpid()}} {{child.pid}}')\ntime.sleep(60)")


def test_a_worker_that_will_not_end_is_ended_with_what_it_started(tmp_path, monkeypatch):
    path = tmp_path / "pids"
    figures = lambda: 100 if not path.exists() or not path.read_text() else 101                                            # noqa: E731
    monkeypatch.setattr(resources, "swap_used", figures)
    stopped("swap", CHILDREN.format(path=str(path)))
    time.sleep(0.2)
    assert not [pid for pid in map(int, path.read_text().split()) if alive(pid)]


@pytest.mark.parametrize("sign", [signal.SIGINT, signal.SIGTERM])
def test_ctrl_c_and_kill_end_the_worker_too(tmp_path, sign):
    path = tmp_path / "pid"
    before = signal.getsignal(sign)

    def send():
        while not path.exists() or not path.read_text():
            time.sleep(0.02)
        os.kill(os.getpid(), sign)
    threading.Thread(target=send, daemon=True).start()
    with watch.interruptible():
        stopped("interrupted", f"import os, time; open({str(path)!r}, 'w').write(str(os.getpid())); time.sleep(60)")
    assert not alive(int(path.read_text())) and signal.getsignal(sign) == before


def test_a_worker_whose_parent_was_killed_ends_by_itself(tmp_path):
    """`kill -9` of the project's process leaves it no chance to end the worker."""
    path, folder = tmp_path / "pid", str(Path(resources.__file__).parent)
    worker = f"import os, sys, time; sys.path.insert(0, {folder!r}); import backend; backend._not_left_behind(); open({str(path)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    parent = subprocess.Popen([sys.executable, "-I", "-c", f"import subprocess, sys; subprocess.Popen([sys.executable, '-I', '-c', {worker!r}], start_new_session=True).wait()"])
    until = time.monotonic() + 15
    while (not path.exists() or not path.read_text()) and time.monotonic() < until:
        time.sleep(0.05)
    parent.kill(), parent.wait()
    pid = int(path.read_text())
    while alive(pid) and time.monotonic() < until:
        time.sleep(0.05)
    assert not alive(pid)
