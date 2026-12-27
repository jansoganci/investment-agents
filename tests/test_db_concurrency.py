"""Two or more processes opening the database at the same time: one upgrade, no lost data (real processes, throwaway databases).

In production any job or Telegram command upgrades on its first connection, so two of them can meet right after a `git pull`."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from shared import config
from shared import db as dbmod
from shared.db import migrations

ROOT = Path(__file__).resolve().parent.parent

# argv: ready-file go-file mode [nap-seconds marker-file]
WORKER = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    from shared import config
    from shared import db as dbmod
    from shared.db import migrations

    ready, go, mode = sys.argv[1:4]
    Path(ready).touch()
    while not Path(go).exists():
        time.sleep(0.002)
    if mode == "init":
        dbmod.init()
        print("ok")
    else:
        conn = dbmod._open(config.db_path())
        steps = None
        if mode == "slow":
            seconds, marker = float(sys.argv[4]), sys.argv[5]
            def nap(value):
                Path(marker).touch()
                time.sleep(value)
                return value
            conn.create_function("nap", 1, nap)
            steps = migrations.STEPS + [(migrations.latest() + 1, f"CREATE TABLE slow_step AS SELECT nap({seconds}) AS x")]
        print(dbmod.upgrade(conn, steps))
""")


def start(tmp_path, name, go, mode, *extra):
    ready = tmp_path / f"ready-{name}"
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    proc = subprocess.Popen([sys.executable, "-c", WORKER, str(ready), str(go), mode, *map(str, extra)],
                            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    wait_for(ready)
    return proc


def wait_for(path, seconds=30):
    deadline = time.monotonic() + seconds
    while not path.exists():
        assert time.monotonic() < deadline, f"{path.name} never appeared"
        time.sleep(0.005)


def finish(procs):
    results = []
    for proc in procs:
        out, err = proc.communicate(timeout=120)
        results.append((proc.returncode, out.strip(), err[-800:]))
    return results


def previous_version_database():
    """A database one step behind, with rows in it."""
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = dbmod._open(path)
    conn.execute("PRAGMA journal_mode = WAL")
    dbmod.upgrade(conn, steps=migrations.STEPS[:-1])
    conn.execute("INSERT INTO stocks (ticker, company, status, created_at) VALUES ('KO', 'Coca-Cola', 'watching', 'x')")
    conn.executemany("INSERT INTO articles (url, site, title, created_at) VALUES (?, 'emtia', 't', 'x')",
                     [(f"https://example.invalid/{i}/",) for i in range(200)])
    conn.commit()
    conn.close()
    return path


def state(path):
    conn = dbmod._open(path)
    try:
        return {"version": dbmod.version(conn),
                "integrity": conn.execute("PRAGMA integrity_check").fetchone()[0],
                "foreign_keys": conn.execute("PRAGMA foreign_key_check").fetchall(),
                "stocks": conn.execute("SELECT count(*) FROM stocks").fetchone()[0],
                "articles": conn.execute("SELECT count(*) FROM articles").fetchone()[0]}
    finally:
        conn.close()


GOOD = {"integrity": "ok", "foreign_keys": [], "stocks": 1, "articles": 200}


def test_eight_processes_upgrading_at_once_apply_each_step_once_and_keep_every_row(env, tmp_path):
    path = previous_version_database()
    go = tmp_path / "go"
    procs = [start(tmp_path, i, go, "upgrade") for i in range(8)]
    go.touch()
    results = finish(procs)
    assert [r[0] for r in results] == [0] * 8, results
    applied = [r[1] for r in results]
    assert applied.count(f"[{migrations.latest()}]") == 1 and applied.count("[]") == 7, applied
    assert state(path) == {"version": migrations.latest(), **GOOD}
    copies = list((config.data_dir() / "pre-upgrade").iterdir())
    assert len(copies) == 1 and state(copies[0]) == {"version": migrations.latest() - 1, **GOOD}


def test_eight_processes_creating_the_database_at_once_leave_one_good_database(env, tmp_path):
    for attempt in range(3):
        for old in config.db_path().parent.glob(config.db_path().name + "*"):
            old.unlink()
        go = tmp_path / f"go-{attempt}"
        procs = [start(tmp_path, f"{attempt}-{i}", go, "init") for i in range(8)]
        go.touch()
        results = finish(procs)
        assert [r[0] for r in results] == [0] * 8, results
        conn = dbmod.connect()
        assert dbmod.version(conn) == migrations.latest()
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        conn.close()


def test_a_slow_upgrade_makes_the_other_process_wait_not_fail(env, tmp_path):
    """The upgrade takes longer than the ordinary 5 s busy wait (a big database: full copy + link check)."""
    path = previous_version_database()
    go, marker = tmp_path / "go", tmp_path / "napping"
    first = start(tmp_path, "slow", go, "slow", 7, marker)
    second_go = tmp_path / "go2"
    second = start(tmp_path, "second", second_go, "upgrade")
    go.touch()
    wait_for(marker)               # the first one holds the write lock and is inside its step
    second_go.touch()
    results = finish([first, second])
    assert [r[0] for r in results] == [0, 0], results
    assert results[1][1] == "[]"
    assert state(path) == {"version": migrations.latest() + 1, **GOOD}


def test_a_process_killed_in_the_middle_of_an_upgrade_changes_nothing(env, tmp_path):
    path = previous_version_database()
    go, marker = tmp_path / "go", tmp_path / "napping"
    victim = start(tmp_path, "victim", go, "slow", 60, marker)
    go.touch()
    wait_for(marker)
    victim.kill()
    victim.communicate(timeout=30)
    assert state(path) == {"version": migrations.latest() - 1, **GOOD}
    conn = dbmod.connect()                       # the next job
    assert dbmod.version(conn) == migrations.latest()
    conn.close()
    assert state(path) == {"version": migrations.latest(), **GOOD}


def test_a_failed_upgrade_removes_its_copy_while_it_still_holds_the_lock(env, monkeypatch):
    """Otherwise a second process could take the lock, save its own copy under the same name (same second), and lose it."""
    path = previous_version_database()
    locked = []
    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.parent.name == "pre-upgrade" and self.suffix == ".sqlite":
            other = dbmod.sqlite3.connect(path, timeout=0)
            try:
                other.execute("BEGIN IMMEDIATE")
                other.rollback()
                locked.append(False)
            except dbmod.sqlite3.OperationalError:
                locked.append(True)
            finally:
                other.close()
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    conn = dbmod._open(path)
    try:
        dbmod.upgrade(conn, steps=migrations.STEPS + [(migrations.latest() + 1, "THIS IS NOT SQL")])
    except dbmod.sqlite3.Error:
        pass
    conn.close()
    assert locked == [True]


def test_switching_to_wal_tries_again_when_another_process_holds_the_file():
    class Busy:
        calls = 0

        def execute(self, sql):
            self.calls += 1
            if self.calls < 3:
                raise dbmod.sqlite3.OperationalError("database is locked")

    conn = Busy()
    dbmod._switch_to_wal(conn)
    assert conn.calls == 3


def test_a_copy_that_cannot_be_removed_does_not_leave_the_upgrade_half_open(env, monkeypatch):
    """A failing step plus a failing cleanup: the upgrade must still be rolled back, the connection restored and the lock freed,
    and the caller must see why the upgrade failed, not why the cleanup did."""
    path = previous_version_database()
    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.parent.name == "pre-upgrade" and self.suffix == ".sqlite":
            raise PermissionError("the folder is read-only")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    conn = dbmod._open(path)
    level = conn.isolation_level
    bad = migrations.STEPS + [(migrations.latest() + 1, "CREATE TABLE half_done (id INTEGER PRIMARY KEY); THIS IS NOT SQL")]
    with pytest.raises(dbmod.sqlite3.OperationalError, match="syntax error") as failure:
        dbmod.upgrade(conn, steps=bad)
    assert not conn.in_transaction
    assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)
    assert conn.execute("PRAGMA busy_timeout").fetchone() == (dbmod._timeout_ms(),)
    assert conn.isolation_level == level
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'half_done'").fetchall() == []
    assert any("could not be removed" in note for note in failure.value.__notes__)
    other = dbmod.sqlite3.connect(path, timeout=0)                       # the write lock is free again
    other.execute("BEGIN IMMEDIATE")
    other.rollback()
    other.close()
    conn.close()
    assert state(path) == {"version": migrations.latest() - 1, **GOOD}
