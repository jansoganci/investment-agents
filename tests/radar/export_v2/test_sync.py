"""The `radar.v2` client against the real Worker (both versions), run by Node on this machine behind a stand-in for Access.
No Cloudflare account and no network. Skipped where Node 22.13 or newer is not installed."""

import json
import os
import subprocess
import urllib.request
from datetime import timedelta

import pytest

from shared import db as dbmod
from shared.db import migrations
from shared.radar import sync as v1
from shared.radar import view
from shared.radar.export_v2 import delta, sync
from shared.radar.export_v2.ledger import Ledger, LedgerMissing
from tests.radar.export_v2.helpers import (SECRET, claim, enrich_settings, enrichment, event, link, post, subject)
from tests.radar.helpers import NOW, radar_settings
from tests.radar.test_sync import CLIENT, NODE, needs_node

TOKEN = "stand-in-secret-of-the-tests"
HERE = os.path.dirname(__file__)


@needs_node
def test_the_workers_own_tests():
    done = subprocess.run([NODE, "--no-warnings", "--test", "worker.test.mjs"], cwd=HERE, capture_output=True, text=True,
                          timeout=300)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


class Receiver:
    def __init__(self, base: str):
        self.base = base
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.http = v1.Http(base, CLIENT, TOKEN, sleep=lambda _: None)

    def set(self, **change):
        self.opener.open(urllib.request.Request(self.base + "/__test/set", data=json.dumps(change).encode()), timeout=30).read()

    def dump(self) -> dict:
        return json.loads(self.opener.open(self.base + "/__test/dump", timeout=30).read())


@pytest.fixture
def receiver():
    if NODE is None:
        pytest.skip("Node 22.13 or newer is not installed")
    process = subprocess.Popen([NODE, "--no-warnings", "serve.mjs"], cwd=HERE, stdout=subprocess.PIPE, text=True,
                               env={**os.environ, "RADAR_TEST_NOW": "2026-12-27T18:00:00Z", "RADAR_TEST_SECRET": TOKEN})
    try:
        yield Receiver(f"http://127.0.0.1:{int(process.stdout.readline())}")
    finally:
        process.terminate()                     # the process this fixture started
        process.wait(timeout=10)


@pytest.fixture
def news(db):
    """Three posts: a strike (an event), its later development, and a price that only moved."""
    ids = {"a": post(db, 1, day=24), "b": post(db, 2, day=25), "c": post(db, 3, day=26)}
    first = enrichment(db, ids["a"], claim(subjects=[subject("commodity:copper"),
                                                     subject("company:name:kurgu", "direct", "context")]))
    later = enrichment(db, ids["b"], claim(effect="inventory_down", metric="inventory"))
    strike = event(db, 1, ids["a"], *first)
    link(db, strike, later[0], "development", "model")
    enrichment(db, ids["c"], claim(kind="observation", metric="price", effect="none"), kind="price_only")
    return {**ids, "event": strike, "claims": first + later}


def ready(db, receiver):
    v1.init(db, receiver.http, NOW)          # the database is bound once, by radar.v1 …
    assert v1.sync(db, receiver.http, "dev", NOW).complete          # … and radar.v2 goes only after a complete sync of it


def run(db, receiver, now=NOW, target="dev"):
    return sync.sync(db, receiver.http, target, now)


def held(receiver):
    dump = receiver.dump()
    return {e["id"]: json.loads(e["body"]) for e in dump["events"]}, {a["article_id"]: json.loads(a["body"]) for a in dump["analyses"]}


def article_id(n):
    return view.item_id(f"https://www.emtiadefteri.com/yazi-{n}/")


def test_a_first_sync_sends_the_projection_and_a_second_sends_nothing(db, news, receiver):
    ready(db, receiver)
    report = run(db, receiver)
    assert (report.sent, report.waiting, report.complete) == (4, 0, True)          # one event, three analyses
    events, analyses = held(receiver)
    assert [a["relation"] for a in events[news["event"]]["articles"]] == ["first", "development"]
    assert set(analyses) == {article_id(1), article_id(2), article_id(3)}
    dump = receiver.dump()
    assert SECRET not in json.dumps(dump)
    assert {(s["entity"], s["family"]) for s in dump["signals"]} >= {("commodity:copper", "supply_pressure"),
                                                                     ("commodity:copper", "inventory_pressure")}
    again = run(db, receiver, NOW + timedelta(minutes=5))
    assert (again.sent, again.waiting, again.complete) == (0, 0, True)
    assert sync.verify(db, receiver.http, "dev").none
    assert dump["max_queries"] <= 50          # what a free Worker may run in one request


def test_the_receiver_takes_a_record_that_was_cut(db, news, receiver):
    many = [claim(subjects=[subject("commodity:copper"), subject(f"company:name:c{i:02d}", "direct")]) for i in range(41)]
    more = enrichment(db, post(db, 4, day=27), *many, at="2026-12-27T17:00:00Z")
    for claim_id in more:
        link(db, news["event"], claim_id, "development", "model")
    ready(db, receiver)
    assert run(db, receiver).complete
    events, _ = held(receiver)
    assert events[news["event"]]["uncertainty"]["truncated"]
    keys = {(e["event_id"], e["key"]) for e in receiver.dump()["event_entities"]}
    mine = [s for s in receiver.dump()["signals"] if s["owner_id"] == news["event"] and not s["entity"].startswith("group:")]
    assert mine and all((news["event"], s["entity"]) in keys for s in mine)


def test_radar_v1_is_untouched_by_it(db, news, receiver):
    ready(db, receiver)
    before = receiver.dump()["items"]
    run(db, receiver)
    assert receiver.dump()["items"] == before and len(before) == 3
    assert {a["article_id"] for a in receiver.dump()["analyses"]} == {i["id"] for i in before}          # the same ids
    assert v1.sync(db, receiver.http, "dev", NOW + timedelta(minutes=5)).sent == 0
    assert v1.verify(db, receiver.http, "dev").none
    assert db.execute("SELECT count(*) FROM radar_deliveries WHERE kind NOT IN ('item', 'day')").fetchone()[0] == 0


def test_the_sync_needs_the_binding_of_radar_v1(db, news, receiver):
    with pytest.raises(v1.SyncError, match="not initialised"):
        run(db, receiver)
    assert receiver.dump()["events"] == []


def test_nothing_is_sent_until_the_news_sync_is_complete(db, news, receiver, monkeypatch):
    v1.init(db, receiver.http, NOW)
    never = run(db, receiver)
    assert (never.sent, never.complete, never.notes) == (0, False, [sync.NEWS_FIRST])          # radar.v1 has not run yet

    real = view.config.settings
    monkeypatch.setattr(view.config, "settings", lambda: {**real(), "radar": {**real()["radar"], "batch_size": 1,
                                                                              "sync": {"daily_write_limit": 30}}})
    assert not v1.sync(db, receiver.http, "dev", NOW).complete          # a first fill that is still under way
    assert run(db, receiver).sent == 0
    assert sync.repair(db, receiver.http, "dev", NOW).notes == [sync.NEWS_FIRST]
    dump = receiver.dump()
    assert dump["events"] == dump["analyses"] == dump["syncs"] == []

    monkeypatch.setattr(view.config, "settings", real)
    assert v1.sync(db, receiver.http, "dev", NOW + timedelta(minutes=1)).complete
    assert run(db, receiver, NOW + timedelta(minutes=2)).complete


def test_an_interrupted_news_sync_closes_the_door_again(db, news, receiver):
    ready(db, receiver)
    post(db, 4, day=27)

    def breaks(method, path, *args):
        answer = receiver.http(method, path, *args)
        if path == "/v1/batches":
            raise v1.Unreachable("the answer was lost")
        return answer

    with pytest.raises(v1.Unreachable):
        v1.sync(db, breaks, "dev", NOW + timedelta(minutes=1))          # a newer sync arrived and was never committed
    assert run(db, receiver).notes == [sync.NEWS_FIRST]


def test_without_the_ledger_table_nothing_is_sent(env, receiver):
    dbmod.config.db_path().parent.mkdir(parents=True, exist_ok=True)
    conn = dbmod._open(dbmod.config.db_path())
    dbmod.upgrade(conn, steps=migrations.STEPS[:25])          # a database from before step 26
    with pytest.raises(LedgerMissing):
        run(conn, receiver)
    conn.execute("INSERT INTO settings (key, value, created_at) VALUES ('radar_source_id', 'x', '2026-12-27T00:00:00Z')")
    conn.commit()
    assert dbmod.upgrade(conn) == [26, 27]      # a new table and new empty columns: what was there stays
    assert conn.execute("SELECT value FROM settings WHERE key = 'radar_source_id'").fetchone() == ("x",)
    assert Ledger(conn).held("dev:anything") == {}
    conn.close()


def test_a_new_article_joins_the_event(db, news, receiver):
    ready(db, receiver)
    run(db, receiver)
    new = post(db, 4, day=27)
    more = enrichment(db, new, claim(), at="2026-12-27T17:00:00Z")
    link(db, news["event"], more[0], "development", "model")
    report = run(db, receiver, NOW + timedelta(minutes=5))
    assert report.sent == 2                                     # the event and the new analysis; the others are unchanged
    events, _ = held(receiver)
    assert len(events[news["event"]]["articles"]) == 3
    assert [a["article_id"] for a in receiver.dump()["event_articles"]].count(article_id(4)) == 1


def test_a_correction_retracts_what_no_longer_holds(db, news, receiver):
    ready(db, receiver)
    run(db, receiver)
    link(db, news["event"], news["claims"][1], "removed", "user")          # the second post was not the same development
    report = run(db, receiver, NOW + timedelta(minutes=5))
    events, analyses = held(receiver)
    assert [a["article_id"] for a in events[news["event"]]["articles"]] == [article_id(1)]
    assert analyses[article_id(2)]["status"] == "waiting_link" and analyses[article_id(2)]["claims"]
    assert not any(s["family"] == "inventory_pressure" and s["owner_id"] == news["event"] for s in receiver.dump()["signals"])
    assert report.complete
    link(db, news["event"], news["claims"][0], "removed", "user")          # now nothing is left in it
    run(db, receiver, NOW + timedelta(minutes=10))
    assert receiver.dump()["events"] == [] and receiver.dump()["event_entities"] == []
    assert sync.verify(db, receiver.http, "dev").none


def test_reclassification_moves_a_signal_to_another_column(db, news, receiver):
    ready(db, receiver)
    run(db, receiver)
    fresh = enrichment(db, news["c"], claim(kind="driver", effect="demand_down", metric="demand_volume"),
                       at="2026-12-27T17:00:00Z", prompt=3, schema=3)
    run(db, receiver, NOW + timedelta(minutes=5))
    signals = [s for s in receiver.dump()["signals"] if s["owner_id"] == article_id(3)]
    assert {s["family"] for s in signals} == {"demand_pressure", "reported", "hypothesis"} and fresh


def test_expired_records_leave_and_the_database_keeps_them(db, news, receiver, monkeypatch):
    ready(db, receiver)
    run(db, receiver)
    radar_settings(monkeypatch, window_days=3)                   # 25, 26, 27 December
    receiver.set(env={"WINDOW_DAYS": "3"})
    run(db, receiver, NOW + timedelta(minutes=5))
    events, analyses = held(receiver)
    assert set(analyses) == {article_id(2), article_id(3)}
    assert [a["article_id"] for a in events[news["event"]]["articles"]] == [article_id(2)]
    radar_settings(monkeypatch, window_days=1)
    receiver.set(env={"WINDOW_DAYS": "1"})
    report = run(db, receiver, NOW + timedelta(minutes=10))
    assert report.complete and receiver.dump()["events"] == [] and receiver.dump()["analyses"] == []
    reasons = db.execute("SELECT DISTINCT kind, op FROM radar_enrich_deliveries WHERE op = 'remove'").fetchall()
    assert sorted(reasons) == [("analysis", "remove"), ("event", "remove")]
    assert db.execute("SELECT count(*) FROM radar_claims").fetchone()[0] == 3


def test_an_interrupted_sync_continues_and_counts_nothing_twice(db, news, receiver, monkeypatch):
    enrich_settings(monkeypatch, batch_size=1)
    ready(db, receiver)
    receiver.set(fail=2)          # the second batch is written, but the answer is lost; the retry gets "taken"
    report = run(db, receiver)
    assert report.complete and report.sent == 4
    assert len(receiver.dump()["events"]) == 1 and len(receiver.dump()["analyses"]) == 3

    calls = []

    def breaks(method, path, *args):
        if path.endswith("/batches"):
            calls.append(path)
            if len(calls) == 2:
                raise v1.Unreachable("the line dropped")
        return receiver.http(method, path, *args)

    receiver.set(rebuild=True)          # a rebuilt cloud database has a new epoch: everything goes again
    ready(db, receiver)
    with pytest.raises(v1.Unreachable):
        sync.sync(db, breaks, "dev", NOW)
    dump = receiver.dump()
    assert len(dump["events"]) + len(dump["analyses"]) == 1 and dump["syncs"] == []          # not complete
    rest = run(db, receiver, NOW + timedelta(minutes=1))
    assert (rest.sent, rest.complete) == (3, True)
    assert sync.verify(db, receiver.http, "dev").none


def test_the_daily_share_stops_the_sync_and_the_rest_goes_later(db, news, receiver, monkeypatch):
    enrich_settings(monkeypatch, batch_size=1, daily_write_limit=20)
    ready(db, receiver)
    first = run(db, receiver)
    assert first.waiting > 0 and not first.complete and "limit" in first.notes[0]
    assert receiver.dump()["syncs"][-1]["completed_at"] is None
    enrich_settings(monkeypatch, batch_size=5, daily_write_limit=12_000)
    assert run(db, receiver, NOW + timedelta(minutes=1)).complete


def test_corrections_go_first_expired_records_last_and_analyses_are_not_crowded_out(db, news):
    current = sync.projection(NOW)
    taken_back, old = "ev_" + "a" * 20, "ev_" + "b" * 20
    current.known.update({("event", taken_back): "2026-12-26", ("event", old): "2026-01-01"})
    have = {("event", key): delta.Held("upsert", "0" * 64, "2026-12-26", 1) for key in (taken_back, old)}
    batches = delta.plan(current, have, NOW, batch_size=1, max_bytes=200_000)
    order = [(e.reason or e.kind, e.record["day"] if e.record else None) for b in batches for e in b.entries]
    assert order == [("retracted", None), ("analysis", "2026-12-26"), ("analysis", "2026-12-25"), ("event", "2026-12-25"),
                     ("analysis", "2026-12-24"), ("expired", None)]


def test_the_charge_is_what_the_ledger_expected(db, news, receiver):
    ready(db, receiver)
    news_alone = {c["name"]: c["used"] for c in receiver.dump()["counters"]}["write:2026-12-27"]
    run(db, receiver)
    link(db, news["event"], news["claims"][1], "removed", "user")
    run(db, receiver, NOW + timedelta(minutes=5))
    expected = Ledger(db).used_today("dev", NOW)[0]
    charged = {c["name"]: c["used"] for c in receiver.dump()["counters"]}
    assert charged["write:enrich:2026-12-27"] == expected
    assert charged["write:2026-12-27"] == news_alone + expected          # the shared day holds both versions


def test_a_database_that_never_had_a_record_removes_nothing(db, news, receiver):
    ready(db, receiver)
    run(db, receiver)
    current = sync.projection(NOW)
    have = {("event", "ev_" + "f" * 20): delta.Held("upsert", "0" * 64, "2026-12-26", 0)}
    with pytest.raises(delta.ChangeRefused):
        delta.plan(current, have, NOW, batch_size=5, max_bytes=200_000)


def test_repair_brings_back_what_the_cloud_lost(db, news, receiver):
    ready(db, receiver)
    run(db, receiver)
    receiver.set(sql="DELETE FROM analyses; UPDATE events SET hash = 'x'")
    lost = sync.verify(db, receiver.http, "dev")
    assert (lost.missing, lost.different) == (3, 1)
    assert sync.repair(db, receiver.http, "dev", NOW + timedelta(minutes=5)).complete
    assert sync.verify(db, receiver.http, "dev").none
