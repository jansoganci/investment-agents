"""The sync client against the real ingest Worker, run by Node on this machine behind a stand-in for Access. No Cloudflare
account and no network. Skipped where Node 22.13 or newer is not installed."""

import json
import os
import shutil
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from shared import clock
from shared.radar import __main__ as cli
from shared.radar import changes, sync, view
from tests.radar.helpers import NOW, SECRET_BODY, article, radar_settings, tag

WORKER = Path(__file__).resolve().parents[2] / "cloud" / "radar-ingest"
CLIENT, SECRET = "client-1.access", "stand-in-secret-of-the-tests"


def _node() -> str | None:
    node = shutil.which("node")
    if not node:
        return None
    major, minor = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()[1:].split(".")[:2]
    return node if (int(major), int(minor)) >= (22, 13) else None


NODE = _node()
needs_node = pytest.mark.skipif(NODE is None, reason="Node 22.13 or newer is not installed")


@needs_node
def test_the_workers_own_tests():
    done = subprocess.run([NODE, "--no-warnings", "--test", "test/contract.test.js", "test/worker.test.js"],
                          cwd=WORKER, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


class Receiver:
    def __init__(self, base: str):
        self.base = base
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.http = sync.Http(base, CLIENT, SECRET, sleep=lambda _: None)

    def set(self, **change):
        self.opener.open(urllib.request.Request(self.base + "/__test/set", data=json.dumps(change).encode()), timeout=30).read()

    def dump(self) -> dict:
        return json.loads(self.opener.open(self.base + "/__test/dump", timeout=30).read())


@pytest.fixture
def receiver():
    if NODE is None:
        pytest.skip("Node 22.13 or newer is not installed")
    process = subprocess.Popen([NODE, "--no-warnings", "test/serve.js"], cwd=WORKER, stdout=subprocess.PIPE, text=True,
                               env={**os.environ, "RADAR_TEST_NOW": "2026-12-27T18:00:00Z", "RADAR_TEST_SECRET": SECRET})
    try:
        yield Receiver(f"http://127.0.0.1:{int(process.stdout.readline())}")
    finally:
        process.terminate()                     # the process this fixture started
        process.wait(timeout=10)


@pytest.fixture
def news(db):
    tag(db, "Bakır", "commodity", maps_to="copper")
    for n in range(1, 4):
        article(db, n, tags=["Bakır"], published=f"2026-12-2{n}T09:00:00Z",
                title=f'Başlık {n} "tırnak" \\ \u0001 \u2028 📈')
    return db


def ready(db, receiver):
    sync.init(db, receiver.http, NOW)


def run(db, receiver, now=NOW, target="dev"):
    return sync.sync(db, receiver.http, target, now)


def test_a_first_sync_sends_the_window_and_a_second_sends_nothing(news, receiver):
    ready(news, receiver)
    report = run(news, receiver)
    assert (report.sent, report.waiting, report.complete) == (6, 0, True)          # 3 posts, 3 days
    held = receiver.dump()
    assert len(held["items"]) == 3 and len(held["days"]) == 3 and len(held["entities"]) == 3
    assert held["syncs"][-1]["completed_at"]
    assert SECRET_BODY not in json.dumps(held)
    conn = view.connect()
    try:
        current = view.build(conn, NOW)
    finally:
        conn.close()
    # the hash computed by the Worker in JavaScript is the hash computed here, odd characters and all
    assert {i["id"]: i["hash"] for i in held["items"]} == {k: changes.record_hash(v) for k, v in current.items.items()}
    assert sync.verify(news, receiver.http, "dev").none

    again = run(news, receiver, NOW + timedelta(minutes=1))
    assert (again.sent, again.waiting, again.complete) == (0, 0, True)
    assert receiver.dump()["syncs"][-1]["batches"] == 0
    assert held["login"] == 0


def test_an_accepted_batch_that_was_never_recorded_is_sent_again_without_harm(news, receiver):
    ready(news, receiver)

    def lose_the_answer(method, path, *rest):
        answer = receiver.http(method, path, *rest)
        if path == "/v1/batches":
            raise sync.Unreachable("cut")
        return answer

    with pytest.raises(sync.Unreachable):
        sync.sync(news, lose_the_answer, "dev", NOW)
    assert news.execute("SELECT count(*) FROM radar_deliveries").fetchone()[0] == 0
    assert receiver.http("GET", "/v1/state")["last_complete"] is None          # an unfinished upload is not complete
    report = run(news, receiver, NOW + timedelta(minutes=1))
    assert (report.sent, report.complete) == (6, True)
    assert len(receiver.dump()["items"]) == 3


def test_two_syncs_in_the_same_second_do_not_share_an_id(news, receiver):
    ready(news, receiver)
    assert run(news, receiver).complete
    article(news, 4, published="2026-12-26T09:00:00Z")
    second = run(news, receiver)
    assert second.sent > 0 and second.complete
    assert [s["sync_id"] for s in receiver.dump()["syncs"]] == ["2026-12-27T18:00:00Z", "2026-12-27T18:00:01Z"]


def test_a_batch_that_arrived_twice_still_completes_the_sync(news, receiver):
    ready(news, receiver)

    def twice(method, path, *rest):
        if path == "/v1/batches":
            receiver.http(method, path, *rest)
        return receiver.http(method, path, *rest)

    report = sync.sync(news, twice, "dev", NOW)
    assert (report.sent, report.complete) == (6, True)
    assert receiver.dump()["syncs"][-1]["completed_at"]


def test_a_failure_in_the_middle_keeps_what_was_accepted(news, receiver, monkeypatch):
    radar_settings(monkeypatch, records_per_batch=2)
    ready(news, receiver)
    calls = []

    def break_the_second(method, path, *rest):
        if path == "/v1/batches":
            calls.append(path)
            if len(calls) == 2:
                raise sync.Unreachable("cut")
        return receiver.http(method, path, *rest)

    with pytest.raises(sync.Unreachable):
        sync.sync(news, break_the_second, "dev", NOW)
    assert news.execute("SELECT count(*) FROM radar_deliveries").fetchone()[0] == 2
    assert run(news, receiver, NOW + timedelta(minutes=1)).sent == 4


def test_the_daily_limit_of_this_machine_spreads_a_fill_over_days(news, receiver, monkeypatch):
    real = view.config.settings
    monkeypatch.setattr(view.config, "settings", lambda: {**real(), "radar": {**real()["radar"], "batch_size": 1,
                                                                              "sync": {"daily_write_limit": 30}}})
    ready(news, receiver)
    first = run(news, receiver)
    assert (first.sent, first.waiting, first.complete) == (2, 4, False) and "limit" in first.notes[0]
    assert receiver.dump()["syncs"][-1]["completed_at"] is None
    same_day = run(news, receiver, NOW + timedelta(minutes=1))
    assert same_day.sent == 0
    receiver.set(now="2026-12-28T18:00:00Z")
    next_day = run(news, receiver, NOW + timedelta(days=1))
    assert next_day.sent >= 2


def test_the_cloud_limit_stops_the_sync_without_an_error(news, receiver):
    ready(news, receiver)
    receiver.set(env={"DAILY_WRITE_LIMIT": "1"})
    report = run(news, receiver)
    assert (report.sent, report.complete) == (0, False) and "cloud" in report.notes[0]


def test_a_full_database_takes_removals_only(news, receiver):
    article(news, 9, published="2026-09-29T09:00:00Z", title="old")
    ready(news, receiver)
    run(news, receiver)
    article(news, 10, published="2026-12-26T09:00:00Z")
    receiver.set(size=400_000_000, now="2026-12-29T18:00:00Z")
    report = run(news, receiver, NOW + timedelta(days=2))
    assert "full" in report.notes[0] and not report.complete
    assert "old" not in [i["title"] for i in receiver.dump()["items"]]          # it left the window and was removed


def test_a_restored_database_is_seen_and_repaired_a_little_at_a_time(news, receiver):
    ready(news, receiver)
    run(news, receiver)
    # what a restored backup looks like: the cloud holds a post this database has never heard of, and has lost one it should hold
    receiver.set(sql="INSERT INTO items SELECT '" + "f" * 64 + "', sort_at, window_day, source, url, 'orphan', published_at, "
                     "first_seen_at, day, text_status, summary_status, summary_en, summary_tr, tags, entities, hash, sync_id "
                     "FROM items LIMIT 1; DELETE FROM items WHERE title LIKE 'Başlık 2%'")
    diff = sync.verify(news, receiver.http, "dev")
    assert (diff.missing, diff.different, diff.extra) == (1, 0, 1)
    assert run(news, receiver, NOW + timedelta(minutes=1)).sent == 0          # an ordinary sync changes nothing by itself
    report = sync.repair(news, receiver.http, "dev", NOW + timedelta(minutes=2))
    assert report.sent == 2 and report.complete
    assert sync.verify(news, receiver.http, "dev").none
    assert len(receiver.dump()["items"]) == 3


def test_a_rebuilt_cloud_database_gets_everything_again_after_init(news, receiver):
    ready(news, receiver)
    run(news, receiver)
    receiver.set(rebuild=True)
    with pytest.raises(sync.SyncError, match="not initialised"):
        run(news, receiver, NOW + timedelta(minutes=1))
    ready(news, receiver)
    assert run(news, receiver, NOW + timedelta(minutes=2)).sent == 6
    assert news.execute("SELECT count(DISTINCT target) FROM radar_deliveries").fetchone()[0] == 2          # nothing erased


def test_a_wrong_or_empty_database_sends_nothing(db, receiver, tmp_path, monkeypatch):
    with pytest.raises(sync.SyncError, match="no news"):
        sync.init(db, receiver.http, NOW)
    article(db, 1)
    ready(db, receiver)
    db.execute("UPDATE settings SET void = 1 WHERE key = 'radar_source_id'")          # a database with another identity
    db.commit()
    with pytest.raises(sync.SyncError, match="another database"):
        sync.init(db, receiver.http, NOW)
    with pytest.raises(sync.SyncError, match="another database"):
        run(db, receiver)
    assert receiver.dump()["items"] == []


def test_a_wrong_token_is_refused_and_no_redirect_is_followed(news, receiver):
    wrong = sync.Http(receiver.base, CLIENT, "not-the-secret", sleep=lambda _: None)
    with pytest.raises(sync.Refused) as caught:
        wrong("GET", "/v1/state")
    assert caught.value.code == "unauthorized"
    assert "not-the-secret" not in str(caught.value)
    assert receiver.dump()["login"] == 0          # the token never reached the sign-in page


def test_the_address_must_be_https():
    with pytest.raises(sync.SyncError, match="https"):
        sync.Http("http://radar-ingest.truecost.lol", "a", "b")


def test_an_unreachable_receiver_is_tried_twice(db):
    waits = []
    http = sync.Http("http://127.0.0.1:1", "a", "b", timeout=2, sleep=waits.append)
    with pytest.raises(sync.Unreachable):
        http("GET", "/v1/state")
    assert waits == [2]


def test_a_token_about_to_expire_is_mentioned(news, receiver, monkeypatch):
    real = view.config.settings
    monkeypatch.setattr(view.config, "settings",
                        lambda: {**real(), "radar": {**real()["radar"], "sync": {"token_expires": "2027-01-10"}}})
    ready(news, receiver)
    assert "expires in 14 day(s)" in run(news, receiver).notes[-1]


# ---- the command

def sync_settings(monkeypatch, **values):
    real = view.config.settings
    monkeypatch.setattr(view.config, "settings", lambda: {**real(), "radar": {**real()["radar"], "sync": values}})


def test_sync_is_off_until_it_is_switched_on(db, capsys, monkeypatch):
    monkeypatch.setattr(sync, "transport_for", lambda target: pytest.fail("nothing may be contacted"))
    assert view.cfg()["sync"]["enabled"] is False          # as shipped
    assert cli.main(["sync", "--target", "prod"]) == 0
    assert "Off" in capsys.readouterr().out
    assert cli.main(["sync", "--target", "prod", "--quiet"]) == 0 and capsys.readouterr().out == ""
    assert db.execute("SELECT count(*) FROM runs").fetchone()[0] == 0


def test_without_a_token_in_the_environment_nothing_is_sent(db, capsys, monkeypatch):
    sync_settings(monkeypatch, enabled=True, targets={"dev": "https://radar-ingest-dev.truecost.lol"})
    monkeypatch.delenv(sync.ID_VAR, raising=False)
    monkeypatch.delenv(sync.SECRET_VAR, raising=False)
    assert cli.main(["sync", "--target", "dev"]) == 1
    assert sync.SECRET_VAR in capsys.readouterr().out


def test_a_scheduled_run_speaks_up_on_the_third_failure_and_a_hand_run_at_once(db, capsys, monkeypatch):
    sync_settings(monkeypatch, enabled=True)

    def gone(target):
        raise sync.Unreachable("the receiver could not be reached (test)")

    monkeypatch.setattr(sync, "transport_for", gone)
    assert [cli.main(["sync", "--target", "dev", "--quiet"]) for _ in range(3)] == [0, 0, 1]
    assert capsys.readouterr().out.count("ERROR") == 1
    assert cli.main(["sync", "--target", "dev"]) == 1


def test_a_second_sync_at_the_same_time_leaves_quietly(db, capsys, monkeypatch):
    from shared.radar import lock

    sync_settings(monkeypatch, enabled=True)
    monkeypatch.setattr(sync, "transport_for", lambda target: pytest.fail("nothing may be contacted"))
    with lock.single_run(sync.LOCK_FILE):
        assert cli.main(["sync", "--target", "dev"]) == 0
    assert capsys.readouterr().out == ""


def eye_run(db, started: datetime, status="running"):
    db.execute("INSERT INTO runs (job, started_at, status) VALUES ('eye', ?, ?)", (clock.utc_iso(started), status))
    db.commit()


def test_a_scheduled_sync_waits_until_the_eye_pass_ends(db):
    eye_run(db, clock.now_utc() - timedelta(minutes=20))
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 3:
            db.execute("UPDATE runs SET status = 'ok' WHERE job = 'eye'")
            db.commit()

    assert sync.wait_for_eye(sleep) is False
    assert waits == [60, 60, 60]


def test_the_wait_for_the_eye_is_bounded(db, monkeypatch):
    sync_settings(monkeypatch, wait_for_eye_minutes=4)
    eye_run(db, clock.now_utc())
    waits = []
    assert sync.wait_for_eye(waits.append) is True and len(waits) == 4


def test_a_finished_or_dead_eye_run_is_not_waited_for(db):
    eye_run(db, clock.now_utc(), status="error")
    eye_run(db, clock.now_utc() - timedelta(hours=4))       # killed: its row was never closed
    assert sync.wait_for_eye(lambda _: pytest.fail("nothing to wait for")) is False


def test_only_a_scheduled_run_waits_for_the_eye(db, monkeypatch):
    sync_settings(monkeypatch, enabled=True)
    waited = []

    def gone(target):
        raise sync.Unreachable("the receiver could not be reached (test)")

    monkeypatch.setattr(sync, "transport_for", gone)
    monkeypatch.setattr(sync, "wait_for_eye", lambda: waited.append(True))
    cli.main(["sync", "--target", "dev"])
    assert waited == []
    cli.main(["sync", "--target", "dev", "--quiet"])
    assert waited == [True]


def test_the_command_from_init_to_verify(news, receiver, capsys, monkeypatch):
    sync_settings(monkeypatch, enabled=True)
    monkeypatch.setattr(sync, "transport_for", lambda target: receiver.http)
    monkeypatch.setattr(cli.sync.clock, "now_utc", lambda: NOW)
    for extra in (["--init"], [], ["--verify"], ["--quiet"]):
        assert cli.main(["sync", "--target", "dev", *extra]) == 0
    out = capsys.readouterr().out
    assert "Initialised" in out and "6 record(s) sent, 0 waiting." in out and "match" in out
    assert out.count("RADAR · sync\n") == 1          # the quiet run had nothing to report
    assert cli.main(["sync", "--target", "local"]) == 2
