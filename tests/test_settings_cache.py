"""settings.yaml is parsed once per content (shared/config.py): a change is seen at once, and nobody can change it for the others."""

import os
import threading

import pytest
import yaml

from shared import config

settings = config.settings         # the real one: conftest puts a changed copy in its place while a test runs


@pytest.fixture
def file(tmp_path, monkeypatch):
    path = tmp_path / "settings.yaml"
    path.write_text("ai: {limit: 25, models: [a, b]}\n", encoding="utf-8")
    monkeypatch.setattr(config, "SETTINGS_FILE", path)
    monkeypatch.setattr(config, "_parsed", None)
    return path


@pytest.fixture
def parses(monkeypatch):
    """How often the file was really parsed."""
    seen, real = [], yaml.safe_load
    monkeypatch.setattr(config.yaml, "safe_load", lambda content: seen.append(content) or real(content))
    return seen


def test_the_real_file_reads_as_before():
    assert settings() == yaml.safe_load(config.SETTINGS_FILE.read_text(encoding="utf-8"))


def test_an_unchanged_file_is_parsed_once(file, parses):
    assert [settings()["ai"]["limit"] for _ in range(5)] == [25] * 5
    assert len(parses) == 1


def test_a_changed_file_is_seen_by_the_running_program(file, parses):
    assert settings()["ai"]["limit"] == 25
    file.write_text("ai: {limit: 30, models: [a, b, c]}\n", encoding="utf-8")
    assert settings() == {"ai": {"limit": 30, "models": ["a", "b", "c"]}}
    assert len(parses) == 2


def test_a_change_of_the_same_size_and_time_is_seen_too(file):
    """What a check of the file's date alone would miss."""
    settings()
    before = file.stat()
    file.write_text("ai: {limit: 26, models: [a, b]}\n", encoding="utf-8")
    os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert (file.stat().st_size, file.stat().st_mtime_ns) == (before.st_size, before.st_mtime_ns)
    assert settings()["ai"]["limit"] == 26


def test_a_replaced_file_is_seen(file, tmp_path):
    """git pull and most editors put a new file in the old one's place."""
    settings()
    new = tmp_path / "new.yaml"
    new.write_text("ai: {limit: 40}\n", encoding="utf-8")
    new.replace(file)
    assert settings() == {"ai": {"limit": 40}}


def test_a_broken_or_missing_file_is_an_error_not_the_old_answer(file):
    settings()
    good = file.read_text(encoding="utf-8")
    file.write_text("ai: {limit: [", encoding="utf-8")
    for _ in range(2):
        with pytest.raises(yaml.YAMLError):
            settings()
    file.unlink()
    with pytest.raises(FileNotFoundError):
        settings()
    file.write_text(good, encoding="utf-8")
    assert settings()["ai"]["limit"] == 25


def test_what_one_module_changes_the_others_do_not_see(file):
    mine, other = settings(), settings()
    mine["ai"]["limit"] = 999                              # a value inside, a list inside, a new key and a removed one
    mine["ai"]["models"].append("x")
    mine["new"] = True
    del mine["ai"]["models"][0]
    expected = {"ai": {"limit": 25, "models": ["a", "b"]}}
    assert other == expected and settings() == expected


def test_threads_never_get_half_a_change_or_each_others_copy(file):
    wrong, stop = [], threading.Event()
    good = ({"ai": {"limit": 25, "models": ["a", "b"]}}, {"ai": {"limit": 30, "models": ["c"]}})

    def read():
        while not stop.is_set():
            got = settings()
            if got not in good:
                wrong.append(got)
            got["ai"]["models"].append("mine")

    threads = [threading.Thread(target=read) for _ in range(4)]
    for t in threads:
        t.start()
    for n in range(100):
        new = file.with_suffix(".new")
        new.write_text(yaml.safe_dump(good[n % 2]), encoding="utf-8")
        new.replace(file)
    stop.set()
    for t in threads:
        t.join()
    assert wrong == []
