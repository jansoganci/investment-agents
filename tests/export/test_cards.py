"""The card files for Decision Desk's "Ajan" page (decision-desk AJAN_PLANI.md; docs/EXPORT_CARDS_PLAN.md)."""

import json

import pytest

from shared.export import __main__ as cli
from shared.export import allowlist, cards, run
from tests.export.test_export import MONDAY_0005, SUNDAY_NOON, add_run, add_stock, chain_week


def entry(db, sid, date, thesis, grade=None, lynch=None):
    db.execute("INSERT INTO card_entries (stock_id, date, record, who, grade, lynch_type, thesis_status, created_at) "
               "VALUES (?, ?, 'fundamental', 'agent_3', ?, ?, ?, 'x')", (sid, date, grade, lynch, thesis))
    db.commit()


def ask(db, sid, year, figure, created, status="open"):
    db.execute("INSERT INTO missing_data (stock_id, year, figure, status, created_at) VALUES (?, ?, ?, ?, ?)",
               (sid, year, figure, status, created))
    db.commit()


def setup(db):
    ko = add_stock(db, "KO", grade="mid", status="watching", in_portfolio="yes")
    db.execute("UPDATE stocks SET exchange = 'NYSE', sector = 'Consumer Staples', lynch_type = 'stalwart', "
               "last_entry = '2026-11-12' WHERE id = ?", (ko,))
    db.commit()
    entry(db, ko, "2026-10-01", "watch")
    entry(db, ko, "2026-11-12", "intact")
    entry(db, ko, "2026-11-20", None)                     # a note: no thesis status, the last one stays
    add_stock(db, "FCX", grade=None, status="candidate", in_portfolio="no")
    return ko


def test_cards_follow_the_contract(db, env):
    setup(db)
    run.sunday(SUNDAY_NOON)
    doc = json.loads(cards.path().read_text())
    assert cards.path() == env["drive"] / "Export" / "cards" / "latest.json"
    assert doc["schema"] == 7 and tuple(doc) == allowlist.CARDS_TOP and doc["sample"] is False
    assert (doc["week"], doc["final"], doc["backfilled"]) == ("2026-W49", False, False)
    assert doc == cards.read("2026-W49")                  # latest.json = the newest weekly card file
    assert doc["cards"] == [
        {"ticker": "FCX", "company": "FCX Inc", "exchange": None, "sector": None, "status": "candidate", "grade": None,
         "lynch_type": None, "thesis_status": None, "last_entry": None, "missing": [], "analysis": None},
        {"ticker": "KO", "company": "KO Inc", "exchange": "NYSE", "sector": "Consumer Staples", "status": "watching",
         "grade": "mid", "lynch_type": "stalwart", "thesis_status": "intact", "last_entry": "2026-11-20", "missing": [],
         "analysis": {"grade_history": [{"date": day, "grade": None} for day in
                       ("2026-10-01", "2026-11-12", "2026-11-20")], "price": None, "financials": None, "comparison": None,
                      "review": {"stage": None, "audit": None, "moat_evidence": None,
                                 "comparison_start": None, "comparison_basis": None}}},
    ]


def test_cards_never_carry_the_portfolio(db, env):
    setup(db)
    run.final(MONDAY_0005)
    text = cards.path().read_text()
    for word in ("in_portfolio", "holdings", "added_by", "yes"):
        assert word not in text


def test_written_even_without_a_counter_run_and_only_when_changed(db, env):
    setup(db)
    assert run.sunday(SUNDAY_NOON) is None                # no chain this week: no weekly file, the cards still go out
    first = cards.path().read_text()
    run.sunday(SUNDAY_NOON)
    assert cards.path().read_text() == first              # same cards: file untouched (no new generated_at)
    db.execute("UPDATE stocks SET grade = 'weak' WHERE ticker = 'KO'")
    db.commit()
    chain_week(db)
    run.final(MONDAY_0005)
    assert [c["grade"] for c in cards.read()["cards"]] == [None, "weak"]


@pytest.mark.parametrize("change", [
    lambda d: d["cards"][0].update(in_portfolio="yes"),
    lambda d: d["cards"][0].update(grade="AL"),
    lambda d: d["cards"][0].update(status=None),
    lambda d: d.update(sample=True),
    lambda d: d["cards"][0].update(missing=None),
    lambda d: d["cards"][0].update(missing=[{"figure": "secret", "year": "2025", "since": "2026-12-01"}]),
    lambda d: d["cards"][0].update(missing=[{"figure": "debt", "year": "2025", "since": "2026-12-01", "value": 1}]),
    lambda d: d.update(week="2026-49"),
])
def test_a_card_outside_the_contract_is_refused(db, env, change):
    setup(db)
    conn = run.connect()
    try:
        doc = cards.build(conn, "2026-W49", final=False, now=SUNDAY_NOON)
    finally:
        conn.close()
    change(doc)
    with pytest.raises(allowlist.ExportError):
        cards.write(doc)
    assert not cards.path().exists()


# --- weekly files and missing figures (docs/EXPORT_CARDS_PLAN.md) ------------------------------------------------------------------

def test_final_week_and_latest(db, env):
    setup(db)
    run.sunday(SUNDAY_NOON)
    chain_week(db)
    run.final(MONDAY_0005)
    assert cards.read("2026-W49")["final"] is True
    assert cards.written_weeks() == ["2026-W49"] and cards.read() == cards.read("2026-W49")
    db.execute("UPDATE stocks SET grade = 'weak' WHERE ticker = 'KO'")
    db.commit()
    run.final(MONDAY_0005)                                # a final card file is never written again
    assert [c["grade"] for c in cards.read("2026-W49")["cards"]] == [None, "mid"]


def test_open_questions_follow_the_wednesday_rule(db, env):
    ko = setup(db)
    fcx = db.execute("SELECT id FROM stocks WHERE ticker = 'FCX'").fetchone()[0]
    old = add_stock(db, "OLD", grade="weak", status="archived", in_portfolio="no")
    ask(db, ko, "2025", "interest", "2026-01-02T10:00:00Z")             # watched: kept however old
    ask(db, ko, "2024", "capex", "2026-11-02T10:00:00Z")                 # answered by a user figure below
    ask(db, ko, "2023", "debt", "2026-11-02T10:00:00Z", status="tag_added")
    ask(db, fcx, "2025", "cash", "2026-11-09T10:00:00Z")                # candidate, 27 days old: kept
    ask(db, fcx, "2024", "cash", "2026-11-07T10:00:00Z")                # candidate, 29 days old: dropped
    ask(db, old, "2025", "net", "2026-12-01T10:00:00Z")                 # archived: never listed
    db.execute("INSERT INTO financials (stock_id, period_end, period_type, figure, value, source, created_at) "
               "VALUES (?, '2024', 'annual', 'capex', 1.0, 'user', 'x')", (ko,))
    db.commit()
    run.sunday(SUNDAY_NOON)
    by = {c["ticker"]: c["missing"] for c in cards.read()["cards"]}
    assert by["KO"] == [{"figure": "interest", "year": "2025", "since": "2026-01-02"}]
    assert by["FCX"] == [{"figure": "cash", "year": "2025", "since": "2026-11-09"}]
    assert by["OLD"] == []


def test_backfill_writes_card_weeks_from_the_entries(db, env):
    ko = setup(db)
    entry(db, ko, "2026-11-25", None, grade="solid", lynch="stalwart")
    add_run(db, "counter", "2026-11-18T06:00:00Z", "2026-11-18T06:00:02Z")   # first Counter run: 2026-W47
    first = cards.path("2026-W48")
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_text('{"keep": true}')                     # an existing file is never touched
    out = run.backfill(now=MONDAY_0005)
    assert "Card files: 2 week(s) (2026-W47…2026-W49)" in out
    assert first.read_text() == '{"keep": true}'
    w47 = cards.read("2026-W47")
    assert (w47["final"], w47["backfilled"]) == (True, True)
    assert [c["ticker"] for c in w47["cards"]] == ["KO"]                 # FCX has no entry yet: absent
    assert w47["cards"][0] == {"ticker": "KO", "company": "KO Inc", "exchange": "NYSE", "sector": "Consumer Staples",
                                    "status": None, "grade": None, "lynch_type": None, "thesis_status": "intact",
                                    "last_entry": "2026-11-20", "missing": None}
    w49 = cards.read("2026-W49")["cards"][0]
    assert (w49["grade"], w49["lynch_type"], w49["thesis_status"], w49["last_entry"]) == ("solid", "stalwart", "intact", "2026-11-25")


def test_cli_cards(db, env, capsys):
    setup(db)
    assert cli.main(["--cards", "--dry"]) == 0
    assert "2 card(s)" in capsys.readouterr().out and not cards.path().exists()
    assert cli.main(["--cards"]) == 0
    assert len(cards.read()["cards"]) == 2 and cards.written_weeks() == [cards.read()["week"]]


def analysis_doc(db, *, publish="yes", ticker="KO", as_of="2026-10-02"):
    from agents.analysis import card
    from shared import drive
    from tests.analysis.test_card import STOCK, SOURCE, ko

    sid = add_stock(db, "KO", grade="mid")
    entry(db, sid, "2026-09-01", None, grade="solid")
    for _ in range(2):
        entry(db, sid, "2026-10-05", None, grade="mid")
    db.execute("INSERT INTO card_entries (stock_id, date, record, who, grade, created_at) "
               "VALUES (?, '2026-10-06', 'note', 'user', 'weak', 'x')", (sid,))
    db.commit()
    path = drive.card_path("KO", "KO Inc")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = card.new_card(dict(STOCK, ticker=ticker)).replace("publish: no", f"publish: {publish}")
    result = ko()
    result.price.update(price=1012.34, as_of=as_of)
    text += card.fundamental_entry(result, SOURCE, "2026-10-05", previous=None)
    if as_of is None:  # simulate a legacy card where source.as_of exists but price.as_of does not
        text = text.replace("  as_of: null\n", "")
    card.write(path, text + "\nPrivate notes must stay local.\n")
    conn = run.connect()
    try:
        return cards.build(conn, "2026-W49", False, now=SUNDAY_NOON)
    finally:
        conn.close()


def test_analysis_has_only_the_dated_close_and_fundamental_entries(db, env):
    doc = analysis_doc(db)
    analysis = doc["cards"][0]["analysis"]
    assert analysis["financials"]["report"] == "10-K"
    assert {k: analysis[k] for k in ("price", "grade_history")} == {"price": {"value": 1012.34, "as_of": "2026-10-02"},
                        "grade_history": [{"date": "2026-09-01", "grade": "solid"},
                                          {"date": "2026-10-05", "grade": "mid"},
                                          {"date": "2026-10-05", "grade": "mid"}]}
    assert "Private" not in json.dumps(doc)
    assert cards.build(db, "2026-W50", False)["cards"][0]["analysis"] == analysis
    past = cards.build(db, "2026-W40", True, backfilled=True)
    assert past["schema"] == 1 and "analysis" not in past["cards"][0]
    assert cards.write(doc)
    assert not cards.write(doc)


@pytest.mark.parametrize("publish,ticker", [("no", "KO"), ("", "KO"), ("yes", "OTHER")])
def test_company_projection_ignores_markdown_publication_but_needs_matching_file(db, env, publish, ticker):
    a = analysis_doc(db, publish=publish, ticker=ticker)["cards"][0]["analysis"]
    assert len(a["grade_history"]) == 3
    assert (a["financials"] is not None) == (ticker == "KO")
    assert (a["price"] is not None) == (ticker == "KO")


@pytest.mark.parametrize("as_of", [None, "2026-10-06", "2026-02-30"])
def test_no_fallback_to_the_analysis_date(db, env, as_of):
    data = analysis_doc(db, as_of=as_of)["cards"][0]["analysis"]
    assert data["price"] is None and len(data["grade_history"]) == 3


@pytest.mark.parametrize("change", [
    lambda a: a.update(sell_questions=[]),
    lambda a: a["price"].update(in_portfolio=True),
    lambda a: a["price"].update(value=True),
    lambda a: a["price"].update(as_of="2026-10-06"),
    lambda a: a["grade_history"][0].update(who="user"),
    lambda a: a["grade_history"][0].update(grade="secret"),
])
def test_nested_contract_is_closed(db, env, change):
    doc = analysis_doc(db)
    change(doc["cards"][0]["analysis"])
    with pytest.raises(allowlist.ExportError):
        cards.write(doc)
    assert not cards.path().exists()


def test_private_notes_and_personal_fields_never_change_the_projection(db, env):
    from shared import drive
    from agents.analysis import card

    doc = analysis_doc(db, publish="no")
    path = drive.find_card("KO")
    card.append(path, card.note_entry("2026-12-06", "My personal position 81235.37"), {"in_portfolio": "yes"})
    db.execute("UPDATE stocks SET in_portfolio='yes', last_entry='2026-12-06'")
    db.execute("INSERT INTO card_entries (stock_id,date,record,who,thesis_status,created_at) "
               "SELECT id,'2026-12-06','note','user','broken','x' FROM stocks")
    db.commit()
    assert cards.build(db, "2026-W49", False, now=SUNDAY_NOON) == doc
    a = doc["cards"][0]["analysis"]
    assert a["price"] and a["financials"]["metrics"]["operating_margin"]
    assert "81235" not in json.dumps(doc)


def test_safe_moat_and_rejection_of_extra_fields(db, env):
    analysis_doc(db)
    db.execute("UPDATE card_entries SET moat_kind='scale', moat_customer='mixed', moat_status='shown' "
               "WHERE date='2026-09-01'")
    db.commit()
    conn = run.connect()
    try:
        doc = cards.build(conn, "2026-W49", False, now=SUNDAY_NOON)
    finally:
        conn.close()
    f = doc["cards"][0]["analysis"]["financials"]
    assert f["moat"] == dict(date="2026-09-01", kind="scale", customer="mixed", status="shown")
    for item, key in [(f, "sell"), (f["moat"], "quote"), (f["metrics"], "holdings"),
                      (f["metrics"]["operating_margin"], "note"), (f["ratios"], "weight")]:
        item[key] = "private"
        with pytest.raises(allowlist.ExportError):
            allowlist.check_cards(doc)
        del item[key]
    f["warnings"] = ["private"]
    with pytest.raises(allowlist.ExportError):
        allowlist.check_cards(doc)


def test_legacy_card_and_latest_review_are_distinct(db, env):
    import sqlite3
    analysis_doc(db, publish="no")
    db.execute("UPDATE card_entries SET thesis_status='intact', moat_status='none', moat_kind='switching_cost', "
               "moat_customer='businesses' WHERE id=(SELECT max(id) FROM card_entries WHERE record='fundamental')")
    db.commit()
    conn = run.connect()
    try:
        k = cards.build(conn, "2026-W49", False)["cards"][0]
        assert k["thesis_status"] is None
        assert k["analysis"]["review"]["stage"] == "new" and k["analysis"]["review"]["audit"] is None
        for col in ("audit_reason", "run_id", "command_id", "unverified"):
            with pytest.raises(sqlite3.DatabaseError):
                conn.execute(f"SELECT {col} FROM card_entries").fetchall()
        db.execute("UPDATE card_entries SET audit_reason='sell', company_audit='partial', moat_reason='no_quote' "
                   "WHERE moat_status='none'")
        db.commit()
        doc = cards.build(conn, "2026-W49", False, now=SUNDAY_NOON)
        review = doc["cards"][0]["analysis"]["review"]
        assert review["audit"] == "partial" and review["moat_evidence"] == "no_quote"
        assert review["comparison_start"] == "2022-12-31" and review["comparison_basis"] == "annual"
        db.execute("UPDATE card_entries SET audit_reason='a private note', unverified=1")
        db.commit()
        assert cards.build(conn, "2026-W49", False, now=SUNDAY_NOON) == doc
    finally:
        conn.close()


def test_undated_legacy_delta_is_not_exported(db, env):
    from shared import drive
    analysis_doc(db)
    p = drive.find_card("KO")
    p.write_text(p.read_text().replace("comparison_start", "old_start"))
    doc = cards.build(db, "2026-W49", False)
    a = doc["cards"][0]["analysis"]
    assert a["financials"]["metrics"]["capital_intensity"]["value"] > 0
    assert a["financials"]["capex_change_3y_points"] is None and a["review"]["comparison_start"] is None


@pytest.mark.parametrize("patch", [{"audit": "sell"}, {"audit_reason": "private"}, {"stage": "buy"},
                                   {"moat_evidence": {"holdings": 1}}, {"comparison_start": "2022-09-30"}])
def test_public_review_fails_closed(db, env, patch):
    doc = analysis_doc(db)
    doc["cards"][0]["analysis"]["review"].update(patch)
    with pytest.raises(allowlist.ExportError):
        allowlist.check_cards(doc)


def test_v6_and_older_files_still_validate(db, env):
    """Files already written (and frozen) before schema 6 have no `valuation` block and must still pass."""
    doc = analysis_doc(db)
    assert doc["schema"] == 7
    valuation = doc["cards"][0]["analysis"]["financials"]["valuation"]
    assert set(valuation) == {"as_of", "fx_as_of", "reasons", "peg_basis", "peg_reason", "fcf_window"}
    for key in ("peg_basis", "peg_reason", "fcf_window"):
        del valuation[key]
    doc["schema"] = 6
    allowlist.check_cards(doc)
    del doc["cards"][0]["analysis"]["financials"]["valuation"]
    doc["schema"] = 5
    allowlist.check_cards(doc)
    doc["schema"] = 4
    del doc["cards"][0]["analysis"]["comparison"]
    allowlist.check_cards(doc)
    doc["schema"] = 3
    del doc["cards"][0]["analysis"]["review"]
    allowlist.check_cards(doc)


def test_comparison_export_is_closed(db, env):
    from agents.analysis.comparison import comparison
    from agents.analysis.measures import Market
    from shared.sec.facts import Facts
    from tests.analysis.test_comparison import filings

    doc = analysis_doc(db)
    a = doc["cards"][0]["analysis"]
    assert a["comparison"] is None
    a["comparison"] = comparison(Facts(filings(), quarters=False), Market())
    assert a["comparison"]["annual"][-1]["end"] == a["financials"]["period_end"]
    allowlist.check_cards(doc)
    for patch in ({"note": "private"}, {"gross_margin": True}, {"current_ratio": float("inf")},
                  {"end": "2025-02-30"}, {"no_dividend": 1}):
        row = a["comparison"]["annual"][0]
        old = row.copy()
        row.update(patch)
        with pytest.raises(allowlist.ExportError):
            allowlist.check_cards(doc)
        a["comparison"]["annual"][0] = old
    a["comparison"]["growth"][2]["start"] = "2022-12-31"
    with pytest.raises(allowlist.ExportError):
        allowlist.check_cards(doc)


def test_valuation_block_is_closed(db, env):
    doc = analysis_doc(db)
    v = doc["cards"][0]["analysis"]["financials"]["valuation"]
    v.update(as_of=doc["cards"][0]["analysis"]["price"]["as_of"], fx_as_of="2026-12-17", reasons=["fx_stale"])
    allowlist.check_cards(doc)
    for bad in ({"reasons": ["any free text"]}, {"as_of": "yesterday"}, {"fx_as_of": 5}, {"reasons": ["no_fx", "no_fx"]},
                {"private": 1}):
        broken = json.loads(json.dumps(doc))
        broken["cards"][0]["analysis"]["financials"]["valuation"].update(bad)
        with pytest.raises(allowlist.ExportError):
            allowlist.check_cards(broken)


def test_a_card_without_valuation_dates_exports_them_as_unknown(db, env):
    from shared.export import company
    price = {"price": 1.0, "as_of": "2026-12-17"}
    assert company.valuation(price, True) == {"as_of": None, "fx_as_of": None, "reasons": []}
    assert company.valuation({"valuation_as_of": "2026-12-17", "reasons": ["nope", "no_fx"]}, False)["as_of"] is None
    assert company.valuation({"valuation_as_of": "2026-12-17", "fx_as_of": "2026-12-16", "reasons": ["nope", "no_fx"]},
                             True) == {"as_of": "2026-12-17", "fx_as_of": "2026-12-16", "reasons": ["no_fx"]}
