import itertools
import json
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from research_prototypes.radar_v5 import __main__ as cli
from research_prototypes.radar_v5 import store
from .conftest import SAMPLES, response_of

ROOT = Path(__file__).resolve().parents[3]
FORBIDDEN = ("shared.db", "shared.ai", "shared.radar.enrich", "agents", "anthropic", "openai", "urllib.request")


@pytest.fixture
def conn():
    conn = sqlite3.connect(":memory:")
    store.create(conn)
    return conn


def save(conn, posts, perfect, i, url=None, text=None, day=None):
    p = posts[i]
    version, what = store.save_post(conn, url or f"https://a.example/{i}", p["title"], text or p["text"], day or p["published_at"], "2030-01-10")
    return version, what, store.save_records(conn, version, perfect[i])


def count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_the_same_post_is_stored_once(conn, posts, perfect):
    first = save(conn, posts, perfect, 2)
    again = save(conn, posts, perfect, 2, text="  " + posts[2]["text"].replace("'", "’"))
    assert first[1:] == ("new", 2) and again == (first[0], "same", 0)
    assert (count(conn, "v5_versions"), count(conn, "v5_records")) == (1, 2)


def test_an_answer_without_records_is_remembered(conn, posts, perfect):
    version, _, stored = save(conn, posts, perfect, 5)
    assert stored == 0 and store.save_records(conn, version, perfect[2]) == 0


def test_a_changed_post_keeps_its_older_version_and_records(conn, posts, perfect):
    old, _, _ = save(conn, posts, perfect, 2)
    new, what, stored = save(conn, posts, perfect, 2, text=posts[2]["text"] + " Ek bilgi.")
    assert what == "changed" and stored == 2 and new != old
    assert conn.execute("SELECT number, text FROM v5_versions ORDER BY number").fetchall()[0] == (1, posts[2]["text"])
    assert count(conn, "v5_records") == 4 and store.link(conn) == 0                             # a post is not linked to itself


def test_a_held_record_is_stored_with_its_reasons_and_goes_nowhere(conn, posts, perfect):
    perfect[2][0]["stated_cause"] = "grev"                 # the post speaks of a leak
    version, _, stored = save(conn, posts, perfect, 2)
    save(conn, posts, perfect, 2, url="https://b.example/x")
    assert stored == 2 and count(conn, "v5_records") == 4 and store.records(conn, version) == [perfect[2][1]]
    assert [(r, why) for v, r, why in store.held(conn) if v == version] == [(perfect[2][0], ["stated_cause: not in the post: 'grev'"])]
    assert store.link(conn) == 1                           # only the accepted ones of the two posts


def test_two_sources_of_one_event_are_linked_and_both_stay(conn, posts, perfect):
    save(conn, posts, perfect, 2)
    save(conn, posts, perfect, 2, url="https://b.example/x", day="2030-01-07")
    assert store.link(conn) == 2 and store.link(conn) == 0
    assert count(conn, "v5_posts") == 2 and count(conn, "v5_records") == 4
    assert {r[0] for r in conn.execute("SELECT why FROM v5_links")} == {"same subject and facility"}


def test_posts_far_apart_are_not_linked(conn, posts, perfect):
    save(conn, posts, perfect, 2)
    save(conn, posts, perfect, 2, url="https://b.example/x", day="2030-02-20")
    assert store.link(conn) == 0


def test_a_shared_subject_alone_or_a_contradiction_links_nothing(perfect):
    a = perfect[2][0]
    assert store.same_event(a, a)
    assert store.same_event(a, perfect[1][0]) is None                                           # copper in Chile stopped; which mine?
    for change in ({"status": "planned"}, {"movement": "resumes"}, {"category": "price"}, {"facility": "Başka", "numbers": []}):
        assert store.same_event(a, {**a, **change}) is None, change


def test_a_record_that_breaks_the_schema_is_not_stored(conn, posts, perfect):
    version, _ = store.save_post(conn, "https://a.example/1", "t", "x", "2030-01-01", "2030-01-01")
    with pytest.raises(ValueError):
        store.save_records(conn, version, [{"event": 1}])
    assert count(conn, "v5_records") == 0 and count(conn, "v5_answers") == 0


# --- the prototype stays apart, and its command is free ---------------------------------------------------------------------------

def test_nothing_in_the_system_imports_it_and_it_loads_no_part_that_calls_or_stores():
    files = itertools.chain((ROOT / "agents").rglob("*.py"), (ROOT / "shared").rglob("*.py"))
    assert [str(f) for f in files if "radar_v5" in f.read_text(encoding="utf-8")] == []
    code = ("import sys, research_prototypes.radar_v5.__main__, research_prototypes.radar_v5.store\n"
            f"print([n for n in sys.modules if any(n == f or n.startswith(f + '.') for f in {FORBIDDEN!r})])")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_the_command_works_without_a_network(tmp_path, posts, perfect, monkeypatch, capsys):
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("a connection was opened"))
    where = [str(SAMPLES / "posts.json"), str(SAMPLES / "labels.json")]
    five, single = tmp_path / "five.json", tmp_path / "single.json"
    five.write_text(json.dumps([{"asked": [1, 2, 3, 4, 5], "response": response_of(perfect)}]))
    single.write_text(json.dumps([{"asked": [i], "response": response_of({i: r}, "length" if i == 4 else "tool_calls")} for i, r in perfect.items()]))
    cli.main(["request", where[0], "--per-call", "5"])
    assert "posts [1, 2, 3, 4, 5]" in capsys.readouterr().out
    cli.main(["labels", *where])
    assert "7 records: usable" in capsys.readouterr().out
    cli.main(["score", *where, str(single), "--against", str(five), "--details"])
    out = capsys.readouterr().out
    assert "4 posts both could answer" in out and "usable answers 4 of 5" in out and "usable answers 5 of 5" in out
