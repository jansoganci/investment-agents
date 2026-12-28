"""Once a day, again after a failure, never twice by accident."""

from datetime import timedelta

import pytest

from shared.radar import lock
from shared.radar.digest import __main__ as cli
from shared.radar.digest import delivery
from shared.radar.digest.options import Options
from tests.radar.digest.scenarios import DAY, NOW, Clock, at

OPTIONS = Options()
TARGET = "telegram"


class Sender:
    def __init__(self, fail=0):
        self.fail, self.got = fail, []

    def __call__(self, text):
        if self.fail:
            self.fail -= 1
            raise TimeoutError("token=SECRET")
        self.got.append(text)


def send(sender, now=NOW, text="özet", day=DAY):
    return delivery.deliver(day, TARGET, lambda: text, sender, now, OPTIONS)


def test_a_digest_is_sent_once(db):
    sender = Sender()
    assert [send(sender), send(sender, NOW + timedelta(minutes=15), text="başka")] == ["sent", "duplicate"]
    assert sender.got == ["özet"]


def test_a_failed_delivery_is_retried_with_the_same_text(db):
    sender = Sender(fail=1)
    assert send(sender) == "failed"
    assert send(sender, NOW + timedelta(minutes=15), text="yeniden üretilmiş") == "sent"
    assert sender.got == ["özet"] and "SECRET" not in delivery.ledger_path().read_text()


def test_retries_end(db):
    sender = Sender(fail=10)
    assert [send(sender) for _ in range(4)] == ["failed", "failed", "failed", "gave_up"]


def test_a_stale_digest_is_not_sent(db):
    send(Sender(fail=1))
    assert send(Sender(), NOW + timedelta(hours=16)) == "expired"


def test_a_run_that_died_while_sending_is_tried_again_only_later(db):
    delivery.record(DAY, TARGET, "rendered", NOW, text="özet")
    delivery.record(DAY, TARGET, "sending", NOW)
    sender = Sender()
    assert send(sender, NOW + timedelta(minutes=5)) == "busy"
    assert send(sender, NOW + timedelta(minutes=11)) == "sent" and sender.got == ["özet"]


def test_two_runs_at_once_send_once(db):
    with lock.single_run(delivery.LOCK):
        assert send(Sender()) == "busy"


def test_the_transport_can_report_a_failure(db):
    assert not delivery.mark(DAY, TARGET, False, NOW)               # nothing was handed over
    sender = Sender()
    send(sender)
    assert delivery.mark(DAY, TARGET, False, NOW)
    assert send(sender, NOW + timedelta(minutes=15)) == "sent" and len(sender.got) == 2
    assert delivery.mark(DAY, TARGET, True, NOW) and send(sender) == "duplicate"


def test_a_line_cut_by_a_crash_hides_nothing(db):
    send(Sender())
    with open(delivery.ledger_path(), "a") as handle:
        handle.write('{"day": "2026-12-')
    assert send(Sender()) == "duplicate"
    delivery.record("2026-12-28", TARGET, "sending", NOW)
    assert delivery.state("2026-12-28", TARGET).attempts == 1


def test_which_day_is_due(db):
    assert delivery.due_day(at(27, 20, 59), TARGET, OPTIONS) is None
    assert delivery.due_day(at(27, 21), TARGET, OPTIONS) == DAY
    assert delivery.due_day(at(28, 9), TARGET, OPTIONS) is None          # never tried: yesterday is not dug up
    send(Sender(fail=1))
    assert delivery.due_day(at(28, 9), TARGET, OPTIONS) == DAY
    assert delivery.due_day(at(28, 13), TARGET, OPTIONS) is None         # too old
    assert delivery.previous_failed("2026-12-28", TARGET)
    assert delivery.due_day(at(27, 20), TARGET, Options(delivery_time="19:45")) == DAY


@pytest.fixture
def clocks(monkeypatch):
    return Clock(monkeypatch)


def test_the_job_prints_once_and_nothing_before_its_time(db, clocks, capsys):
    clocks.set(at(27, 20))
    assert cli.main(["run"]) == 0 and capsys.readouterr().out == ""
    clocks.set(at(27, 21))
    assert cli.main(["run"]) == 0
    assert capsys.readouterr().out.startswith("📰 GÜNLÜK HABER ÖZETİ · 27.12.2026")
    clocks.set(at(27, 21, 15))
    assert cli.main(["run"]) == 0 and capsys.readouterr().out == ""
    assert cli.main(["status", "--date", DAY]) == 0 and "sent · 1 attempt" in capsys.readouterr().out


def test_preview_records_nothing(db, clocks, capsys):
    clocks.set(at(27, 12))
    assert cli.main(["preview"]) == 0
    assert "GÜNLÜK HABER ÖZETİ" in capsys.readouterr().out and not delivery.ledger_path().exists()


def test_a_job_that_cannot_build_says_so_once_a_day(db, clocks, monkeypatch, capsys):
    def broken(*args):
        raise RuntimeError("Bearer abcdef")

    real = cli._message
    monkeypatch.setattr(cli, "_message", broken)
    clocks.set(at(27, 21))
    assert cli.main(["run"]) == 1
    first = capsys.readouterr().out
    assert first.startswith("ERROR · radar-digest") and "abcdef" not in first
    assert cli.main(["run"]) == 1 and capsys.readouterr().out == ""
    monkeypatch.setattr(cli, "_message", real)
    clocks.set(at(27, 21, 30))
    assert cli.main(["run"]) == 0 and "GÜNLÜK" in capsys.readouterr().out        # the error did not use up the day


def test_wrong_arguments(capsys):
    for argv in ([], ["run", "now"], ["mark", "--date", DAY], ["preview", "--date", "yesterday"]):
        assert cli.main(argv) == 2
    assert "usage" in capsys.readouterr().err
