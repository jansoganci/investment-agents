import json
from datetime import timedelta

import pytest

from shared import ai, runlog
from shared.ai.fake import FakeAI
from shared.radar import translate, view
from tests.radar.helpers import NOW, SECRET_BODY, article, radar_settings, turkish


def run(db, now=NOW):
    with runlog.run(translate.JOB) as r:
        return translate.translate_pending(db, r, now)


def stored(db):
    return [r[0] for r in db.execute("SELECT text FROM radar_translations ORDER BY rowid")]


def statuses(now=NOW):
    conn = view.connect()
    try:
        return [i["summary_status"] for i in view.build(conn, now).items.values()]
    finally:
        conn.close()


@pytest.fixture
def on(monkeypatch):
    radar_settings(monkeypatch, enabled=True)
    return FakeAI(turkish).install(monkeypatch)


def test_nothing_is_asked_while_translation_is_switched_off(db, monkeypatch):
    fake = FakeAI(turkish).install(monkeypatch)
    article(db, 1)
    stats = run(db)
    assert fake.calls == [] and stats.waiting == 1 and "switched off" in stats.note
    assert db.execute("SELECT count(*) FROM radar_translation_log").fetchone() == (0,)


def test_a_sentence_is_translated_once_and_stored(db, on):
    article(db, 1)
    assert run(db).translated == 1
    assert stored(db) == ["TR Copper output rose 3.6% in Chile."]
    assert statuses() == ["ready"]
    later = run(db, NOW + timedelta(days=3))
    assert later.translated == 0 and len(on.calls) == 1


def test_the_same_sentence_in_two_articles_is_asked_once(db, on):
    article(db, 1)
    article(db, 2, sentence="Copper  output rose 3.6% in Chile. ")
    assert run(db).translated == 1 and len(json.loads(on.calls[0][2])) == 1
    assert statuses() == ["ready", "ready"]


def test_only_the_english_sentence_is_sent(db, on):
    article(db, 1)
    run(db)
    job, system, prompt = on.calls[0]
    assert job == "cheap" and json.loads(prompt) == {"0": "Copper output rose 3.6% in Chile."}
    assert SECRET_BODY not in system + prompt and "Başlık" not in prompt


def test_cut_empty_and_old_articles_are_not_asked(db, on):
    article(db, 1, cut=True)
    article(db, 2, sentence="")
    article(db, 3, sentence="Old news.", published="2026-01-01T09:00:00Z")
    assert run(db).translated == 0 and on.calls == []


def test_sentences_go_in_batches(db, monkeypatch, on):
    radar_settings(monkeypatch, enabled=True, batch_size=10)
    for n in range(25):
        article(db, n, sentence=f"Output rose {n}%.")
    assert run(db).translated == 25 and [len(json.loads(c[2])) for c in on.calls] == [10, 10, 5]


@pytest.mark.parametrize("answer,reason", [
    (lambda j, s, p: {"0": "TR üretim %4,1 arttı."}, "numbers_differ"),
    (lambda j, s, p: {"0": "Hemen alın: üretim %3,6 arttı."}, "advice"),
    (lambda j, s, p: {"0": ""}, "not_answered"),
    (lambda j, s, p: {}, "not_answered"),
    (lambda j, s, p: "not json", "unusable_answer"),
    (lambda j, s, p: {"0": "TR 3.6% " + "a" * 700}, "too_long"),
])
def test_an_answer_that_cannot_be_trusted_is_not_stored(db, monkeypatch, answer, reason):
    radar_settings(monkeypatch, enabled=True)
    FakeAI(answer).install(monkeypatch)
    article(db, 1)
    stats = run(db)
    assert (stats.translated, stats.failed, stats.waiting) == (0, 1, 1) and stored(db) == []
    assert db.execute("SELECT status, reason FROM radar_translation_log ORDER BY id DESC LIMIT 1").fetchone() == ("failed", reason)


def test_a_failed_sentence_is_retried_later_on_its_own_and_given_up_after_three_tries(db, monkeypatch):
    radar_settings(monkeypatch, enabled=True)
    fake = FakeAI(lambda j, s, p: "not json").install(monkeypatch)
    article(db, 1, sentence="Output rose 1%.")
    run(db)
    run(db, NOW + timedelta(hours=1))                      # too soon
    assert len(fake.calls) == 1
    article(db, 2, sentence="Output rose 2%.")
    run(db, NOW + timedelta(hours=21))
    assert [len(json.loads(c[2])) for c in fake.calls] == [1, 1, 1]          # the new one first, then the retry, alone
    for day in (2, 3, 4):
        run(db, NOW + timedelta(days=day))
    assert len(fake.calls) == 6                            # three tries each
    assert statuses(NOW + timedelta(days=4)) == ["failed", "failed"]


def test_a_sentence_someone_else_is_asking_is_left_alone_until_that_run_is_dead(db, on):
    article(db, 1)
    digest = view.sentence_hash("Copper output rose 3.6% in Chile.")
    translate._log(db, None, digest, "started", None, NOW)
    db.commit()
    run(db, NOW + timedelta(hours=1))
    assert on.calls == []
    assert run(db, NOW + timedelta(hours=21)).translated == 1


def test_radar_stops_at_its_own_monthly_ceiling(db, monkeypatch, on):
    radar_settings(monkeypatch, enabled=True, monthly_max_usd=0.001)
    article(db, 1)
    stats = run(db)
    assert on.calls == [] and "Radar's monthly AI limit" in stats.note
    assert db.execute("SELECT count(*) FROM radar_translation_log").fetchone() == (0,)          # nothing was claimed


def test_radars_ceiling_counts_only_radars_calls(db, monkeypatch, on):
    radar_settings(monkeypatch, enabled=True, monthly_max_usd=1)
    with runlog.run("eye") as other:
        ai.log_reply(db, other, ai.Reply("", "deepseek", "deepseek-v4-flash", 1, 1, 5.0, "cheap"))
    article(db, 1)
    assert run(db).translated == 1
    assert 0 < translate.month_spend(db) < 0.01


def test_the_program_wide_limit_asks_nothing_and_costs_no_try(db, on):
    ai.log_reply(db, None, ai.Reply("", "deepseek", "deepseek-v4-flash", 1, 1, 30.0, "strong"))
    article(db, 1)
    stats = run(db)
    assert on.calls == [] and "monthly AI limit" in stats.note
    assert [r[0] for r in db.execute("SELECT status FROM radar_translation_log ORDER BY id")] == ["started", "not_sent"]
    assert translate.pending(db, NOW) and translate._asked_today(db, NOW) == 0


def test_an_outage_stops_the_run(db, monkeypatch):
    radar_settings(monkeypatch, enabled=True, batch_size=1)
    fake = FakeAI(turkish).install(monkeypatch)
    fake.fail = {"deepseek", "openrouter"}
    article(db, 1, sentence="One.")
    article(db, 2, sentence="Two.")
    stats = run(db)
    assert "translation stopped" in stats.note and stats.failed == 1 and stats.waiting == 2
    assert db.execute("SELECT count(*) FROM radar_translation_log WHERE status = 'started'").fetchone() == (1,)


def test_the_daily_and_per_run_limits_hold(db, monkeypatch, on):
    radar_settings(monkeypatch, enabled=True, per_run_max=2, per_day_max=3, batch_size=10)
    for n in range(8):
        article(db, n, sentence=f"Output rose {n}%.")
    assert run(db).translated == 2
    assert run(db).translated == 1          # the day's limit
    assert run(db).translated == 0
    assert run(db, NOW + timedelta(days=1)).translated == 2


def test_an_unknown_model_override_stops_without_raising(db, on):
    db.execute("INSERT INTO settings (key, value, created_at) VALUES ('model.cheap', 'no-such-model', 'x')")
    db.commit()
    article(db, 1)
    stats = run(db)
    assert on.calls == [] and "unknown model" in stats.note


def test_translations_are_kept_for_good(db, on):
    article(db, 1)
    run(db)
    for table in ("radar_translations", "radar_translation_log"):
        with pytest.raises(Exception, match="append-only"):
            db.execute(f"DELETE FROM {table}")
