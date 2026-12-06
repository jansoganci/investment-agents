"""Publishing the export to Decision Desk (docs/PUBLISH_PLAN.md). A local bare repository stands in for GitHub and a small Python
script stands in for Decision Desk's `dogrula`; no network, no node."""

import json
import subprocess
import sys

import pytest

from shared import config
from shared.export import __main__ as cli
from shared.export import publish, write

PATH = "veri/analiz/candidates"

CHECK = """import json, pathlib, sys
for p in pathlib.Path("veri").rglob("*.json"):
    if "BAD LABEL" in p.read_text(encoding="utf-8"):
        print("hata 1, uyarı 0")
        print(f"hata: {p}: bad label")
        sys.exit(1)
print("dogrula: ok")
"""

# a pre-receive hook that refuses as many pushes as the number in its counter file
HOOK = """#!/bin/sh
f="$(dirname "$0")/../refuse"
[ -f "$f" ] || exit 0
n=$(cat "$f")
[ "$n" -gt 0 ] || exit 0
echo $((n - 1)) > "$f"
echo "refused by test hook" >&2
exit 1
"""


def git(cwd, *args):
    res = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd), *args],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return res.stdout.strip()


@pytest.fixture
def dd(env, tmp_path, monkeypatch):
    """origin (bare, main with a check script and other data), the publish clone inside DATA_DIR, and a second working copy."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    (origin / "hooks" / "pre-receive").write_text(HOOK)
    (origin / "hooks" / "pre-receive").chmod(0o755)
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    (seed / "araclar").mkdir()
    (seed / "araclar" / "check.py").write_text(CHECK)
    (seed / "veri").mkdir()
    (seed / "veri" / "notlar.json").write_text("[]\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "seed")
    git(seed, "remote", "add", "origin", str(origin))
    git(seed, "push", "-q", "origin", "main")
    env["data"].mkdir(parents=True, exist_ok=True)
    clone = env["data"] / "decision-desk-publish"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)
    real = config.settings
    monkeypatch.setattr(config, "settings", lambda: {**real(), "export": {
        "publish_clone": "decision-desk-publish", "publish_path": PATH,
        "publish_check": [sys.executable, "araclar/check.py"]}})
    return {"origin": origin, "clone": clone, "seed": seed}


def doc(week, final=False, label="Freeport-McMoRan"):
    return {"schema": 1, "sample": False, "week": week, "status": "ok", "final": final, "backfilled": False,
            "run_at": "2026-12-06T06:00:02Z", "window_from": "2026-11-29T06:00:02Z", "window_to": "2026-12-06T06:00:02Z",
            "generated_at": "2026-12-06T09:00:00Z", "sources": ["emtia"],
            "rows": [{"kind": "stock", "key": "FCX", "ticker": "FCX", "exchange": "NYSE", "label": label, "posts_7d": 7,
                      "rank": 1, "has_card": False, "grade": None, "status": None, "source": "emtia"}]}


def head(dd):
    return git(dd["origin"], "rev-parse", "main")


def remote_file(dd, name):
    return json.loads(git(dd["origin"], "show", f"main:{PATH}/{name}"))


def test_publishes_the_files_and_is_silent(dd):
    write.write_week(doc("2026-W49"))
    assert publish.publish() is None
    assert remote_file(dd, "2026-W49.json")["final"] is False
    assert remote_file(dd, "latest.json")["week"] == "2026-W49"
    assert remote_file(dd, "index.json")["weeks"] == ["2026-W49"]
    log = git(dd["origin"], "log", "-1", "--format=%an <%ae>|%s", "main")
    assert log == f"{publish.BOT_NAME} <{publish.BOT_EMAIL}>|veri: yatırım analizi 2026-W49 (geçici)"
    changed = git(dd["origin"], "diff", "--name-only", "main~1", "main").splitlines()
    assert all(n.startswith(PATH + "/") for n in changed)


def test_nothing_changed_means_no_commit(dd):
    write.write_week(doc("2026-W49"))
    publish.publish()
    before = head(dd)
    assert publish.publish() is None
    assert head(dd) == before


def test_monday_final_is_a_second_commit_then_never_again(dd):
    write.write_week(doc("2026-W49"))
    publish.publish()
    write.write_week(doc("2026-W49", final=True))
    publish.publish()
    assert remote_file(dd, "2026-W49.json")["final"] is True
    assert git(dd["origin"], "log", "-1", "--format=%s", "main") == "veri: yatırım analizi 2026-W49 (final)"
    before = head(dd)
    write.write_week(doc("2026-W49", final=True, label="changed"))   # a final week is never written again
    publish.publish()
    assert head(dd) == before


def test_backfill_is_one_commit(dd):
    for w in ("2026-W47", "2026-W48", "2026-W49"):
        write.write_week(doc(w, final=True))
    publish.publish()
    assert git(dd["origin"], "log", "-1", "--format=%s", "main") == "veri: yatırım analizi 2026-W47…2026-W49 (3 hafta)"
    assert git(dd["origin"], "rev-list", "--count", "main") == "2"


def test_check_failure_pushes_nothing_and_leaves_the_clone_clean(dd):
    write.write_week(doc("2026-W49", label="BAD LABEL"))
    before = head(dd)
    with pytest.raises(publish.PublishError, match="Decision Desk check failed: hata: .*bad label"):
        publish.publish()
    assert head(dd) == before
    assert git(dd["clone"], "status", "--porcelain") == ""
    assert not (dd["clone"] / PATH).exists()


def test_a_file_outside_the_contract_is_never_copied(dd, env):
    write.write_week(doc("2026-W49"))
    bad = doc("2026-W50")
    bad["rows"][0]["points"] = 2
    (env["drive"] / "Export" / "candidates" / "2026-W50.json").write_text(json.dumps(bad))
    before = head(dd)
    with pytest.raises(publish.PublishError, match="2026-W50.json"):
        publish.publish()
    assert head(dd) == before


def test_an_unknown_file_name_stops_the_run(dd, env):
    write.write_week(doc("2026-W49"))
    (env["drive"] / "Export" / "candidates" / "holdings.json").write_text("{}")
    with pytest.raises(publish.PublishError, match="unexpected file"):
        publish.publish()


def test_another_writer_pushed_in_between(dd):
    """The Cursor agent writes veri/ to main too: the clone follows it, our commit goes on top."""
    write.write_week(doc("2026-W49"))
    publish.publish()
    (dd["seed"] / "veri" / "notlar.json").write_text("[1]\n")
    git(dd["seed"], "commit", "-qam", "other writer")
    git(dd["seed"], "pull", "-q", "--rebase", "origin", "main")
    git(dd["seed"], "push", "-q", "origin", "main")
    write.write_week(doc("2026-W49", final=True))
    publish.publish()
    assert git(dd["origin"], "log", "--format=%s", "-2", "main").splitlines() == [
        "veri: yatırım analizi 2026-W49 (final)", "other writer"]


def test_a_refused_push_is_retried_once(dd):
    (dd["origin"] / "refuse").write_text("1")
    write.write_week(doc("2026-W49"))
    assert publish.publish() is None
    assert remote_file(dd, "2026-W49.json")["week"] == "2026-W49"


def test_a_commit_left_behind_is_pushed_by_the_next_run(dd):
    (dd["origin"] / "refuse").write_text("2")
    write.write_week(doc("2026-W49"))
    before = head(dd)
    with pytest.raises(publish.PublishError, match="push refused"):
        publish.publish()
    assert head(dd) == before
    assert publish.publish() is None          # nothing new in Drive, but the local commit goes out
    assert remote_file(dd, "2026-W49.json")["week"] == "2026-W49"


def test_a_hand_edited_clone_is_refused(dd):
    write.write_week(doc("2026-W49"))
    (dd["clone"] / "veri" / "notlar.json").write_text("[2]\n")
    with pytest.raises(publish.PublishError, match="local changes"):
        publish.publish()


def test_no_export_files_is_silent_even_without_a_clone(db, capsys):
    assert cli.main(["--publish"]) == 0
    assert capsys.readouterr().out == ""


def test_cli_reports_a_missing_clone(db, capsys):
    write.write_week(doc("2026-W49"))
    assert cli.main(["--publish"]) == 1
    assert "no decision-desk clone" in capsys.readouterr().out


# --- cards (decision-desk AJAN_PLANI.md) -------------------------------------------------------------------------------------------

def card_doc(grade="mid", week="2026-W49"):
    return {"schema": 1, "sample": False, "week": week, "final": False, "backfilled": False,
            "generated_at": "2026-12-06T09:00:00Z", "cards": [
        {"ticker": "KO", "company": "Coca-Cola Co", "exchange": "NYSE", "sector": "Consumer Staples", "status": "watching",
         "grade": grade, "lynch_type": "stalwart", "thesis_status": "intact", "last_entry": "2026-11-12",
         "missing": [{"figure": "interest", "year": "2025", "since": "2026-11-02"}]}]}


def test_cards_are_published_next_to_the_weeks(dd):
    from shared.export import cards

    write.write_week(doc("2026-W49"))
    cards.write(card_doc())
    assert publish.publish() is None
    assert json.loads(git(dd["origin"], "show", "main:veri/analiz/cards/latest.json"))["cards"][0]["ticker"] == "KO"
    assert remote_file(dd, "2026-W49.json")["week"] == "2026-W49"
    cards.write(card_doc("weak"))                          # only the cards changed
    publish.publish()
    assert git(dd["origin"], "log", "-1", "--format=%s", "main") == "veri: ajan kartları"
    changed = git(dd["origin"], "diff", "--name-only", "main~1", "main").splitlines()
    assert changed == ["veri/analiz/cards/2026-W49.json", "veri/analiz/cards/latest.json"]


def test_cards_alone_are_published(dd):
    from shared.export import cards

    cards.write(card_doc())
    assert publish.publish() is None
    assert json.loads(git(dd["origin"], "show", "main:veri/analiz/cards/latest.json"))["cards"][0]["grade"] == "mid"
    assert json.loads(git(dd["origin"], "show", "main:veri/analiz/cards/2026-W49.json"))["week"] == "2026-W49"


def test_a_card_file_with_a_wrong_week_stops_the_publish(dd):
    from shared.export import cards

    cards.write(card_doc())
    cards.path("2026-W48").write_text(json.dumps(card_doc(week="2026-W47")))
    before = head(dd)
    with pytest.raises(publish.PublishError, match="2026-W48.json holds week 2026-W47"):
        publish.publish()
    assert head(dd) == before


def test_a_bad_cards_file_stops_the_publish(dd):
    from shared.export import cards

    bad = card_doc()
    bad["cards"][0]["in_portfolio"] = "yes"
    cards.path().parent.mkdir(parents=True, exist_ok=True)
    cards.path().write_text(json.dumps(bad))
    before = head(dd)
    with pytest.raises(publish.PublishError, match="cards/latest.json"):
        publish.publish()
    assert head(dd) == before
