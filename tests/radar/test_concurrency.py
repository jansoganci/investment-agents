"""Overlapping runs, budget exhaustion and killed runs (independent review of PR #76)."""

import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from shared import ai, clock, runlog
from shared.ai import ProviderError, backends
from shared.ai.fake import FakeAI
from shared.radar import translate, view
from tests.radar.helpers import NOW, article, radar_settings, turkish

NEXT_MONTH = NOW + timedelta(days=10)


def run(db, now=NOW):
    with runlog.run(translate.JOB) as r:
        return translate.translate_pending(db, r, now)


def overlap(monkeypatch, db, *, before_claim=None):
    """Start a second run just before the first one claims its sentences; return what the second one reported."""
    real, second = translate._claim, []

    def claim(*args, **kwargs):
        if not second:
            second.append(None)          # the second run must not start a third
            if before_claim:
                before_claim()
            second[0] = run(db)
        return real(*args, **kwargs)
    monkeypatch.setattr(translate, "_claim", claim)
    return second


@pytest.fixture
def on(monkeypatch):
    radar_settings(monkeypatch, enabled=True)
    return FakeAI(turkish).install(monkeypatch)


def test_the_daily_limit_holds_when_a_second_run_starts_before_the_first_claims(db, monkeypatch, on):
    radar_settings(monkeypatch, enabled=True, per_day_max=1)
    article(db, 1, sentence="Output rose 1%.")
    second = overlap(monkeypatch, db, before_claim=lambda: article(db, 2, sentence="Output rose 2%."))
    first = run(db)
    assert len(on.calls) == 1
    assert first.translated == 1 and second[0].translated == 0 and "another translation run" in second[0].note


def test_an_overlapping_run_never_asks_the_same_sentence(db, monkeypatch, on):
    article(db, 1)
    overlap(monkeypatch, db)
    run(db)
    assert len(on.calls) == 1
    assert db.execute("SELECT count(*) FROM radar_translations").fetchone() == (1,)


def test_an_overlapping_run_cannot_add_to_the_months_spend(db, monkeypatch):
    radar_settings(monkeypatch, enabled=True, monthly_max_usd=0.03)          # room for one call's worst case, not two
    fake = FakeAI(turkish, output_tokens=16000).install(monkeypatch)
    article(db, 1, sentence="Output rose 1%.")
    overlap(monkeypatch, db, before_claim=lambda: article(db, 2, sentence="Output rose 2%."))
    run(db)
    assert len(fake.calls) == 1 and translate.month_spend(db, NOW) <= 0.03


# --- the ceiling ----------------------------------------------------------------------------------------------------------

def test_no_call_is_made_when_its_worst_case_does_not_fit(db, monkeypatch):
    radar_settings(monkeypatch, enabled=True, monthly_max_usd=0.01)
    fake = FakeAI(turkish).install(monkeypatch)
    article(db, 1)
    stats = run(db)
    assert fake.calls == [] and "monthly AI limit" in stats.note and translate.month_spend(db, NOW) == 0


def test_calls_whose_cost_is_never_learnt_stay_counted_until_the_month_ends(db, monkeypatch):
    radar_settings(monkeypatch, enabled=True, monthly_max_usd=0.05)
    fake = FakeAI(turkish).install(monkeypatch)
    fake.fail.add("deepseek")                                # billed or not is unknown: no tokens come back
    for n in range(1, 4):
        article(db, n, sentence=f"Output rose {n}%.")
    for hours in (0, 1, 2, 3):
        stats = run(db, NOW + timedelta(hours=hours * 21))
    assert translate.month_spend(db, NOW) <= 0.05 and "monthly AI limit" in stats.note
    fake.fail.clear()
    assert run(db, NEXT_MONTH).translated == 3 and translate.month_spend(db, NEXT_MONTH) < 0.01


def test_a_billed_call_is_counted_at_its_real_cost(db, monkeypatch, on):
    article(db, 1)
    run(db)
    assert translate.month_spend(db, NOW) == pytest.approx(db.execute("SELECT sum(cost_usd) FROM ai_calls").fetchone()[0])


@pytest.mark.parametrize("model", [{"provider": "openrouter", "model": "deepseek/deepseek-v4-flash"},
                                   {"provider": "deepseek", "model": "a-model-without-a-price"}])
def test_no_call_is_made_when_its_price_has_no_upper_bound(db, monkeypatch, on, model):
    monkeypatch.setattr(ai, "chain", lambda job, conn=None, name=None: [model])
    article(db, 1)
    assert "translation stopped" in run(db).note and on.calls == []


def test_a_radar_call_is_one_request(db, monkeypatch):
    """The provider library would send a failed request twice more; those sends would be outside the reservation."""
    radar_settings(monkeypatch, enabled=True)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "not-a-real-key")
    options = []

    class Client:
        def with_options(self, **kwargs):
            options.append(kwargs)
            raise ProviderError("stop before anything is sent")

    monkeypatch.setattr(backends, "make_openai", lambda *args: Client())
    article(db, 1)
    run(db)
    assert options == [{"max_retries": 0}]


# --- a run that crosses midnight ------------------------------------------------------------------------------------------

def crossing(monkeypatch, start, after_first_call, **limits):
    """A run with one sentence a call, whose clock moves to `after_first_call` while the first call is out."""
    radar_settings(monkeypatch, enabled=True, batch_size=1, **limits)
    now = [start]
    monkeypatch.setattr(clock, "now_utc", lambda: now[0])

    def model(job, system, prompt):
        now[0] = after_first_call
        return turkish(job, system, prompt)
    return FakeAI(model, output_tokens=16000).install(monkeypatch), now


def run_on_the_clock(db):
    with runlog.run(translate.JOB) as r:
        return translate.translate_pending(db, r)


def logged(db, table, column, value):
    return [r[0] for r in db.execute(f"SELECT created_at FROM {table} WHERE {column} = ? ORDER BY id", (value,))]


def test_a_call_after_the_utc_month_ends_is_counted_in_the_new_month(db, monkeypatch):
    before = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
    after = datetime(2027, 1, 1, 0, 0, 1, tzinfo=timezone.utc)
    fake, _ = crossing(monkeypatch, before, after, monthly_max_usd=0.03)     # each month has room for one call, not two
    article(db, 1, sentence="Output rose 1%.")
    article(db, 2, sentence="Output rose 2%.")
    assert run_on_the_clock(db).translated == 2 and len(fake.calls) == 2
    assert logged(db, "radar_ai_spend", "kind", "reserved") == ["2026-12-31T23:59:59Z", "2027-01-01T00:00:01Z"]
    one_call = db.execute("SELECT cost_usd FROM ai_calls ORDER BY id LIMIT 1").fetchone()[0]
    december = db.execute("SELECT sum(usd) FROM radar_ai_spend WHERE created_at < '2027-01-01'").fetchone()[0]
    assert december == pytest.approx(one_call) and translate.month_spend(db, after) == pytest.approx(one_call)


def test_the_new_months_ceiling_still_holds_after_the_boundary(db, monkeypatch):
    before = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
    after = datetime(2027, 1, 1, 0, 0, 1, tzinfo=timezone.utc)
    fake, _ = crossing(monkeypatch, before, after, monthly_max_usd=0.03)
    for n in (1, 2, 3):
        article(db, n, sentence=f"Output rose {n}%.")
    stats = run_on_the_clock(db)
    assert len(fake.calls) == 2 and "monthly AI limit" in stats.note and translate.month_spend(db, after) <= 0.03


def test_a_call_after_istanbul_midnight_counts_toward_the_new_day(db, monkeypatch):
    before = datetime(2026, 12, 27, 20, 59, 59, tzinfo=timezone.utc)         # 23:59:59 in Istanbul
    after = datetime(2026, 12, 27, 21, 0, 1, tzinfo=timezone.utc)            # 00:00:01 the next day
    fake, _ = crossing(monkeypatch, before, after, per_day_max=2)
    article(db, 1, sentence="Output rose 1%.")
    article(db, 2, sentence="Output rose 2%.")
    run_on_the_clock(db)
    assert logged(db, "radar_translation_log", "status", "started") == ["2026-12-27T20:59:59Z", "2026-12-27T21:00:01Z"]
    article(db, 3, sentence="Output rose 3%.")
    article(db, 4, sentence="Output rose 4%.")
    assert run_on_the_clock(db).translated == 1 and len(fake.calls) == 3      # the new day had one place left


# --- a run that dies ------------------------------------------------------------------------------------------------------

DIES_IN_THE_CALL = """
import os, signal, sys
from shared import ai, config, db as dbmod, runlog
from shared.radar import translate
from tests.radar.helpers import NOW

real = config.settings
def settings():
    data = real()
    data["radar"]["translation"].update(enabled=True, per_day_max=2, max_attempts=1)
    return data
config.settings = settings

def model(*args):
    print("asking", flush=True)
    sys.stdin.readline()                          # the test looks around, then lets the process die
    os.kill(os.getpid(), signal.SIGKILL)
ai.BACKENDS.clear()                               # even with real keys in .env, no provider can be reached
ai.BACKENDS["deepseek"] = model

conn = dbmod.connect()
with runlog.run(translate.JOB) as r:
    translate.translate_pending(conn, r, NOW)
"""


def test_a_killed_run_frees_the_lock_and_the_sentence_and_its_money_stays_counted(db, monkeypatch):
    radar_settings(monkeypatch, enabled=True, per_day_max=2, max_attempts=1)
    fake = FakeAI(turkish).install(monkeypatch)
    article(db, 1)
    child = subprocess.Popen([sys.executable, "-c", DIES_IN_THE_CALL], cwd=Path(__file__).parents[2], text=True,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert child.stdout.readline().strip() == "asking"
        assert "another translation run" in run(db).note and fake.calls == []       # another process holds the lock
        child.communicate("die\n", timeout=60)
    finally:
        child.kill()
    held = translate.month_spend(db, NOW)
    assert child.returncode == -9 and held > 0

    later = NOW + timedelta(minutes=5)
    assert run(db, later).translated == 1 and len(fake.calls) == 1                  # its one try was given back
    assert translate.month_spend(db, NOW) > held                                    # what the dead run set aside stays
    assert translate.month_spend(db, NEXT_MONTH) == 0                               # in that month only
    log = [r[0] for r in db.execute("SELECT status FROM radar_translation_log ORDER BY id")]
    assert log == ["started", "interrupted", "started", "succeeded"]
    digest = view.sentence_hash("Copper output rose 3.6% in Chile.")
    assert db.execute("SELECT count(*) FROM radar_translations WHERE input_hash = ?", (digest,)).fetchone() == (1,)


def test_a_killed_run_still_uses_its_place_in_the_days_limit(db, monkeypatch):
    """It may have asked the model, so the day's count is not given back; the next day is free again."""
    radar_settings(monkeypatch, enabled=True, per_day_max=1)
    fake = FakeAI(turkish).install(monkeypatch)
    article(db, 1)
    translate._log(db, None, view.sentence_hash("Copper output rose 3.6% in Chile."), "started", None, NOW)
    db.commit()
    assert run(db).translated == 0 and fake.calls == []
    assert run(db, NOW + timedelta(days=1)).translated == 1
