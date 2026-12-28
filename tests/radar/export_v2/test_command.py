"""`python -m shared.radar` with both syncs, against the combined Worker run by Node on this machine (made-up records, no
Cloudflare account, no network): what switches radar.v2 on, the order of the two, and how it is verified and recovered."""

from datetime import timedelta

import pytest

from shared.radar import __main__ as cli
from shared.radar import lock, view
from shared.radar import sync as v1
from shared.radar.export_v2 import sync
from tests.radar.export_v2.helpers import SECRET, claim, enrich_settings, enrichment, event, post
from tests.radar.export_v2.test_sync import news, receiver  # noqa: F401 — fixtures
from tests.radar.helpers import NOW
from tests.radar.test_sync import receiver as old_receiver  # noqa: F401 — the Worker with radar.v1 only, as deployed


def switches(monkeypatch, *, enabled=True, after_sync=False, news_sync=True, **news_values):
    real = view.config.settings

    def patched():
        data = real()
        radar = {**data["radar"], "sync": {"enabled": news_sync, **news_values},
                 "enrich_sync": {**data["radar"]["enrich_sync"], "enabled": enabled, "after_sync": after_sync}}
        return {**data, "radar": radar}
    monkeypatch.setattr(view.config, "settings", patched)


def wired(monkeypatch, receiver, fail=None):
    """The command talks to `receiver`; returns the paths it asked for. `fail` = (path part, exception) breaks one route."""
    asked = []

    def transport(method, path, *args):
        asked.append(path.split("?")[0])
        if fail and fail[0] in path:
            raise fail[1]
        return receiver.http(method, path, *args)

    monkeypatch.setattr(v1, "transport_for", lambda target: transport)
    monkeypatch.setattr(v1.clock, "now_utc", lambda: NOW)
    return asked


def runs(db):
    return db.execute("SELECT job, status FROM runs ORDER BY id").fetchall()


def cli_run(*args):
    return cli.main([args[0], "--target", "dev", *args[1:]])


def v2_paths(asked):
    return [p for p in asked if p.startswith("/v2/")]


@pytest.fixture
def bound(db, news, receiver):
    v1.init(db, receiver.http, NOW)
    return news


def test_radar_v2_is_off_as_shipped(db, capsys, monkeypatch):
    assert (sync.settings()["enabled"], sync.settings()["after_sync"]) == (False, False)
    monkeypatch.setattr(v1, "transport_for", lambda target: pytest.fail("nothing may be contacted"))
    for extra in ([], ["--verify"], ["--repair"]):
        assert cli_run("enrich-sync", *extra) == 0
        assert "Off" in capsys.readouterr().out
    assert runs(db) == []


def test_one_switch_alone_sends_nothing(db, capsys, monkeypatch):
    monkeypatch.setattr(v1, "transport_for", lambda target: pytest.fail("nothing may be contacted"))
    switches(monkeypatch, news_sync=False, after_sync=True)
    assert cli_run("enrich-sync") == 0 and "Off" in capsys.readouterr().out
    switches(monkeypatch, enabled=False, after_sync=True, news_sync=False)
    assert cli_run("enrich-sync") == 0


@pytest.mark.parametrize("enabled, after_sync", [(False, False), (True, False), (False, True)])
def test_an_ordinary_sync_stays_radar_v1_unless_both_switches_say_more(db, bound, receiver, monkeypatch, enabled, after_sync):
    switches(monkeypatch, enabled=enabled, after_sync=after_sync)
    asked = wired(monkeypatch, receiver)
    assert cli_run("sync") == 0 and cli_run("sync", "--quiet") == 0
    assert v2_paths(asked) == [] and runs(db) == [("radar-sync", "ok")] * 2
    assert receiver.dump()["analyses"] == []


def test_after_a_complete_news_sync_the_enrichment_follows_as_its_own_run(db, bound, receiver, capsys, monkeypatch):
    switches(monkeypatch, after_sync=True)
    asked = wired(monkeypatch, receiver)
    assert cli_run("sync") == 0
    first_v2 = next(n for n, p in enumerate(asked) if p.startswith("/v2/"))
    assert "/v1/commit" in asked[:first_v2]          # the news was committed before radar.v2 was even asked
    assert runs(db) == [("radar-sync", "ok"), ("radar-enrich-sync", "ok")]
    out = capsys.readouterr().out
    assert "RADAR · sync\n" in out and "4 record(s) sent, 0 waiting." in out
    dump = receiver.dump()
    assert len(dump["items"]) == 3 and len(dump["events"]) == 1 and len(dump["analyses"]) == 3
    assert SECRET not in str(dump)

    assert cli_run("sync", "--quiet") == 0 and capsys.readouterr().out == ""          # nothing to report, twice
    assert cli_run("sync", "--verify") == 0 and "RADAR · enrich" not in capsys.readouterr().out


def test_a_news_sync_that_is_not_complete_keeps_the_enrichment_back(db, bound, receiver, capsys, monkeypatch):
    switches(monkeypatch, after_sync=True, daily_write_limit=30)
    asked = wired(monkeypatch, receiver)
    assert cli_run("sync") == 0
    assert "radar.v1 is not complete" in capsys.readouterr().out
    assert cli_run("sync", "--quiet") == 0
    assert "enrich" not in capsys.readouterr().out          # the news sync has already said why
    assert cli_run("enrich-sync") == 0 and cli_run("enrich-sync", "--repair") == 0
    assert "Not started" in capsys.readouterr().out
    assert v2_paths(asked) == [] and ("radar-enrich-sync", "ok") not in runs(db)


@pytest.mark.parametrize("broken", [("/v1/batches", v1.Unreachable("cut")), ("/v1/commit", v1.Refused(409, "incomplete"))])
def test_a_failed_news_sync_keeps_the_enrichment_back(db, bound, receiver, monkeypatch, broken):
    switches(monkeypatch, after_sync=True)
    asked = wired(monkeypatch, receiver, broken)
    assert cli_run("sync") == 1 and cli_run("enrich-sync") == 1
    assert v2_paths(asked) == [] and runs(db) == [("radar-sync", "error")] * 2


def test_a_paused_receiver_keeps_the_enrichment_back(db, bound, receiver, monkeypatch):
    switches(monkeypatch, after_sync=True)
    asked = wired(monkeypatch, receiver)
    receiver.set(sql="UPDATE meta SET value = '1' WHERE key = 'paused'")
    assert cli_run("sync") == 0 and v2_paths(asked) == []


def test_a_failing_enrichment_leaves_the_news_sync_as_it_was(db, bound, receiver, capsys, monkeypatch):
    switches(monkeypatch, after_sync=True)
    wired(monkeypatch, receiver, ("/v2/enrichment/batches", v1.Unreachable("cut")))
    assert [cli_run("sync", "--quiet") for _ in range(3)] == [0, 0, 1]          # spoken up the third time, like radar.v1
    assert capsys.readouterr().out.count("ERROR") == 1
    assert runs(db) == [("radar-sync", "ok"), ("radar-enrich-sync", "error")] * 3
    assert v1.failures_in_a_row() == 0 and v1.failures_in_a_row(sync.JOB) == 3
    assert len(receiver.dump()["items"]) == 3 and receiver.dump()["analyses"] == []


def test_a_cloud_without_migration_0002_takes_the_news_and_says_what_is_missing(db, news, receiver, capsys, monkeypatch):
    receiver.set(rebuild=True, upTo="0001_init.sql")
    v1.init(db, receiver.http, NOW)
    switches(monkeypatch, after_sync=True)
    wired(monkeypatch, receiver)
    assert cli_run("sync", "--quiet") == 1          # told at once: waiting does not repair it
    out = capsys.readouterr().out
    assert "0002" in out and "schema" in out
    assert runs(db) == [("radar-sync", "ok"), ("radar-enrich-sync", "error")] and len(receiver.dump()["items"]) == 3


def test_the_worker_deployed_today_takes_the_news_and_has_no_radar_v2(db, news, old_receiver, capsys, monkeypatch):
    v1.init(db, old_receiver.http, NOW)
    switches(monkeypatch, after_sync=True)
    wired(monkeypatch, old_receiver)
    assert cli_run("sync") == 1
    assert "no radar.v2 routes" in capsys.readouterr().out
    assert runs(db) == [("radar-sync", "ok"), ("radar-enrich-sync", "error")] and len(old_receiver.dump()["items"]) == 3


def test_by_hand_verify_and_repair(db, bound, receiver, capsys, monkeypatch):
    switches(monkeypatch)
    asked = wired(monkeypatch, receiver)
    assert cli_run("enrich-sync") == 0          # radar.v1 first, in the same command
    assert runs(db) == [("radar-sync", "ok"), ("radar-enrich-sync", "ok")]
    assert cli_run("enrich-sync", "--verify") == 0 and "match" in capsys.readouterr().out

    receiver.set(sql="DELETE FROM analyses; UPDATE events SET hash = 'x'")          # what a damaged copy looks like
    del asked[:]
    assert cli_run("enrich-sync", "--verify") == 1
    assert "3 missing, 1 different" in capsys.readouterr().out
    assert not any(p.startswith("/v1/batches") or p.endswith("/commit") for p in asked)          # verify only reads
    assert cli_run("enrich-sync", "--repair") == 0
    assert cli_run("enrich-sync", "--verify") == 0
    assert len(receiver.dump()["analyses"]) == 3


def test_a_rebuilt_cloud_database_gets_both_again(db, bound, receiver, monkeypatch):
    switches(monkeypatch, after_sync=True)
    wired(monkeypatch, receiver)
    assert cli_run("sync") == 0
    receiver.set(rebuild=True)
    assert cli_run("sync") == 1          # not bound: neither version sends
    assert cli_run("sync", "--init") == 0 and cli_run("sync") == 0
    dump = receiver.dump()
    assert (len(dump["items"]), len(dump["events"]), len(dump["analyses"])) == (3, 1, 3)


def test_a_new_article_travels_in_both_and_the_ids_agree(db, bound, receiver, monkeypatch):
    switches(monkeypatch, after_sync=True)
    wired(monkeypatch, receiver)
    assert cli_run("sync") == 0
    new = post(db, 4, day=27)
    event(db, 2, new, *enrichment(db, new, claim(cause="weather"), at="2026-12-27T17:00:00Z"))
    monkeypatch.setattr(v1.clock, "now_utc", lambda: NOW + timedelta(minutes=5))
    assert cli_run("sync") == 0
    dump = receiver.dump()
    assert {a["article_id"] for a in dump["analyses"]} == {i["id"] for i in dump["items"]} and len(dump["items"]) == 4


def test_a_second_command_at_the_same_time_says_so_and_sends_nothing(db, capsys, monkeypatch):
    switches(monkeypatch)
    monkeypatch.setattr(v1, "transport_for", lambda target: pytest.fail("nothing may be contacted"))
    with lock.single_run(v1.LOCK_FILE):
        assert cli_run("enrich-sync") == 0
    assert "Another sync" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["enrich-sync"], ["enrich-sync", "--target", "local"],
                                  ["enrich-sync", "--target", "dev", "--quiet"], ["enrich-sync", "--target", "dev", "--init"]])
def test_arguments_it_does_not_know(argv, capsys):
    assert cli.main(argv) == 2 and "usage" in capsys.readouterr().out
