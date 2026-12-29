"""Tests run side by side (`-n auto`): each has a database and folders of its own."""

import os
from pathlib import Path

import pytest

from shared import config


@pytest.mark.parametrize("n", range(12))
def test_a_test_sees_only_its_own_database_and_files(db, env, n):
    assert db.execute("SELECT count(*) FROM runs").fetchone()[0] == 0
    db.execute("INSERT INTO runs (job, started_at, status) VALUES (?, '2030-01-01T00:00:00Z', 'running')", (f"test-{n}",))
    db.commit()
    assert [r[0] for r in db.execute("SELECT job FROM runs")] == [f"test-{n}"]
    mine = config.drive_dir() / "same-name.txt"
    assert not mine.exists()
    mine.parent.mkdir(parents=True, exist_ok=True)
    mine.write_text(str(n), encoding="utf-8")
    assert mine.read_text(encoding="utf-8") == str(n)


def test_every_worker_writes_under_a_folder_of_its_own(env, tmp_path):
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    assert worker is None or f"popen-{worker}" in tmp_path.parts
    home = Path.home() / "investment-agents-data"
    for path in (config.db_path(), config.data_dir(), config.drive_dir()):
        assert tmp_path in path.parents and home not in path.parents
