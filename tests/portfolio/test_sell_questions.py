"""An unanswered sell suggestion (roadmap 10.6, D3; rule 57): opened by agent 3, asked every Wednesday, answered with sold or keep."""

from agents.analysis import card
from shared import drive, open_items, sell_questions
from tests.portfolio.helpers import do, freeze, make_card, prices, stock

SENT = {"trigger": "grade_weak", "status": "sent"}


def held_stock(db, monkeypatch, ticker="NEM"):
    sid = stock(db, ticker, grade="weak", company=f"{ticker} Corp")
    prices(db, ticker, [("2026-12-11", 50.0)])
    freeze(monkeypatch, "2026-12-13")
    make_card(ticker, f"{ticker} Corp")
    do("bought", "10", ticker, "50", "2026-12-11")
    return sid


def ask(db, sid, day="2026-12-06", sell=SENT, grade="weak", status=None, held=True):
    out = sell_questions.after_analysis(db, sid, day, None, held, grade, status, sell)
    db.commit()
    return out


def rows(db):
    return db.execute("SELECT trigger, opened, status, closed_why FROM sell_questions ORDER BY id").fetchall()


def test_add_months_keeps_the_day_or_the_month_end():
    assert sell_questions.add_months("2026-12-13", 6) == "2027-06-13"
    assert sell_questions.add_months("2026-08-31", 6) == "2027-02-28"
    assert sell_questions.add_months("2026-01-15", 24) == "2028-01-15"


def test_only_a_sent_suggestion_on_a_held_stock_opens_one_question(db, monkeypatch):
    sid = held_stock(db, monkeypatch)
    assert ask(db, sid, sell={"trigger": "grade_weak", "status": "held"}) is None          # held back by the auditor: not asked
    assert ask(db, sid, held=False) is None and rows(db) == []                             # not held: not asked
    assert "asked every Wednesday" in ask(db, sid)
    ask(db, sid, day="2026-12-09")                                                          # the same trigger again: no second row
    assert rows(db) == [("grade_weak", "2026-12-06", "open", None)]


def test_the_question_closes_when_the_trigger_is_gone_and_a_new_trigger_replaces_it(db, monkeypatch):
    sid = held_stock(db, monkeypatch)
    ask(db, sid)
    ask(db, sid, day="2026-12-09", sell=None, grade="weak")                                 # still weak, no new suggestion: stays
    assert rows(db)[-1][2] == "open"
    assert "trigger is gone" in ask(db, sid, day="2026-12-10", sell=None, grade="mid")
    ask(db, sid, day="2026-12-11", sell={"trigger": "thesis_broken", "status": "sent"}, grade="mid", status="broken")
    ask(db, sid, day="2026-12-12", sell={"trigger": "grade_weak", "status": "sent"}, grade="weak", status="broken")
    assert rows(db) == [("grade_weak", "2026-12-06", "closed", "trigger_gone"),
                        ("thesis_broken", "2026-12-11", "closed", "replaced"),
                        ("grade_weak", "2026-12-12", "open", None)]


def test_still_holds_keeps_a_question_when_the_value_is_unknown():
    assert sell_questions.still_holds("grade_weak", "unclear", None)
    assert sell_questions.still_holds("mid_after_solid", "mid", None) and not sell_questions.still_holds("mid_after_solid", "solid", None)
    assert sell_questions.still_holds("thesis_broken", "solid", None) and not sell_questions.still_holds("thesis_broken", "weak", "intact")


def test_the_wednesday_message_asks_it_first(db, env, monkeypatch):
    sid = held_stock(db, monkeypatch)
    ask(db, sid)
    db.execute("INSERT INTO missing_data (stock_id, year, figure, status, created_at) VALUES (?, '2024', 'capex', 'open', 'x')", (sid,))
    db.commit()
    lines, items = open_items.build(db, "2026-12-16")
    text = "\n".join(lines)
    assert lines[:2] == ["WEDNESDAY · 2026-12-16 · 2 things wait for you", "1 sell question · 1 figure"]
    assert lines[3] == "SELL SUGGESTIONS WAITING FOR YOUR ANSWER (1)"
    assert "NEM · the grade fell to weak · open since 2026-12-06 (10 days)" in text
    assert "  sold → sold <qty> NEM <price>" in text and "  keep → keep NEM <months> <reason>" in text
    assert text.index("SELL SUGGESTIONS") < text.index("FIGURES SEC DOES NOT HAVE")


def test_keep_notes_the_reason_hides_the_question_and_brings_it_back_on_its_date(db, env, monkeypatch):
    sid = held_stock(db, monkeypatch)
    ask(db, sid)
    code, text = do("keep", "NEM", "6")
    assert code == 1 and "usage" in text
    assert do("keep", "NEM", "25", "x")[0] == 1                                               # 1 to 24 months
    assert do("keep", "KO", "6", "x")[0] == 1                                                 # not in the system
    code, text = commands_preview("keep", "NEM", "6", "gold", "is", "a", "cycle")
    assert code == 0 and text.startswith("CONFIRM") and "until 2027-06-13" in text
    assert rows(db)[0][2] == "open"                                                           # nothing changes before yes
    code, text = do("keep", "NEM", "6", "gold", "is", "a", "cycle")
    assert code == 0 and "The question comes back on 2027-06-13" in text
    assert db.execute("SELECT status, keep_reason, kept_on, ask_again FROM sell_questions").fetchone() == (
        "kept", "gold is a cycle", "2026-12-13", "2027-06-13")
    body = drive.find_card("NEM").read_text()
    assert "Not selling (sell suggestion of 2026-12-06 (the grade fell to weak)): gold is a cycle. Asked again on 2027-06-13" in body
    assert db.execute("SELECT source FROM card_entries ORDER BY id DESC").fetchone()[0] == "/keep"
    assert open_items.collect(db, "2026-12-16").sell == []                                    # not asked until its date
    back = "\n".join(open_items.build(db, "2027-06-16")[0])
    assert "NEM · the grade fell to weak" in back and "On 2026-12-13 you kept it: gold is a cycle" in back


def test_undo_of_keep_asks_again(db, env, monkeypatch):
    sid = held_stock(db, monkeypatch)
    ask(db, sid)
    code, text = do("keep", "NEM", "3", "waiting", "for", "Q4")
    number = int(text.split("#")[1].split()[0])
    code, text = do("undo", str(number))
    assert code == 0 and "The sell question is asked again." in text
    assert db.execute("SELECT status, keep_reason FROM sell_questions").fetchone() == ("open", None)
    assert "the \"not selling\" note above no longer stands" in drive.find_card("NEM").read_text()
    assert len(open_items.collect(db, "2026-12-16").sell) == 1


def test_a_partial_sale_keeps_asking_the_last_one_closes_and_its_undo_reopens(db, env, monkeypatch):
    sid = held_stock(db, monkeypatch)
    ask(db, sid)
    do("sold", "4", "NEM", "50", "2026-12-11")
    assert rows(db)[0][2] == "open"
    code, text = commands_preview("sold", "6", "NEM", "50", "2026-12-12")
    assert "the open sell question of NEM closes as sold" in text
    code, text = do("sold", "6", "NEM", "50", "2026-12-12")
    assert code == 0 and "The sell question is closed (sold)." in text
    assert rows(db) == [("grade_weak", "2026-12-06", "closed", "sold")]
    number = int(text.split("#")[1].split()[0])
    do("undo", str(number))
    assert rows(db) == [("grade_weak", "2026-12-06", "open", None)]


def commands_preview(*argv):
    from shared import commands

    return commands.run(list(argv))


def test_resolved_names_how_the_question_ended(db, env, monkeypatch):
    sid = held_stock(db, monkeypatch)
    ask(db, sid)
    lines, items = open_items.build(db, "2026-12-09")
    open_items.save("2026-12-09", lines, items)
    do("sold", "10", "NEM", "50", "2026-12-12")
    text = "\n".join(open_items.build(db, "2026-12-16")[0])
    assert text.splitlines()[0] == "WEDNESDAY · 2026-12-16 · nothing waits for you"
    assert text.splitlines()[-1] == "Resolved since last time: 1 (NEM sell question (sold))"


def test_backfill_opens_a_question_for_an_older_suggestion_that_still_holds(db, env, monkeypatch):
    sid = held_stock(db, monkeypatch)
    other = held_stock(db, monkeypatch, "KO")
    db.execute("UPDATE stocks SET grade = 'mid' WHERE id = ?", (other,))
    db.commit()
    entry = "\n## {d} · fundamental · agent_3 · 10-Q\n### Summary\nTest.\n```yaml\ngrade: {g}\n{s}```\n"
    for ticker, sid_ in (("NEM", sid), ("KO", other)):
        path = drive.find_card(ticker)
        card.append(path, entry.format(d="2026-11-08", g="weak", s="sell_suggestion:\n  trigger: grade_weak\n  status: sent\n"), {})
        card.append(path, entry.format(d="2026-11-15", g="weak", s=""), {})                 # no new suggestion, still weak
        db.execute("INSERT INTO card_entries (stock_id, date, record, who, grade, created_at) "
                   "VALUES (?, '2026-11-08', 'fundamental', 'agent_3', 'weak', 'x')", (sid_,))
    db.commit()
    out = sell_questions.backfill(db, "2026-12-13")
    assert "NEM: question opened for the sell suggestion of 2026-11-08 (grade_weak)" in out
    assert "KO: sell suggestion of 2026-11-08 (grade_weak), but its trigger is gone now; not asked" in out
    assert rows(db) == [("grade_weak", "2026-11-08", "open", None)]
    assert db.execute("SELECT card_entry_id FROM sell_questions").fetchone()[0] is not None
    assert "NEM: a question is already open; nothing to do" in sell_questions.backfill(db, "2026-12-13")      # safe twice


def test_a_question_row_is_never_deleted(db, monkeypatch):
    import sqlite3

    import pytest

    sid = held_stock(db, monkeypatch)
    ask(db, sid)
    with pytest.raises(sqlite3.DatabaseError):
        db.execute("DELETE FROM sell_questions")
