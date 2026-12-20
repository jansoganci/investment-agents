"""Exercise the actual Telegram-facing commands with temporary cards, SQLite and a fake model."""
import re

from agents.analysis import ai, card
from shared import commands, drive, notify
from shared.ai.fake import FakeAI
from shared.commands import kpis, stocks
from tests.analysis.test_ai_parts import SHOWN, THESIS, handler
from tests.fixtures.loader import FixtureSources


def test_analyze_and_read_only_card_show_the_same_kpis(db, monkeypatch):
    fake = FakeAI(handler()).install(monkeypatch)
    src = FixtureSources()
    monkeypatch.setattr(stocks, "SOURCES", src)
    code, preview = commands.run(["analyze", "NVDA"])
    assert code == 0 and "estimated cost" in preview and "FİNANSAL" not in preview and not fake.calls
    code, reply = commands.run(["analyze", "NVDA", "--yes"])
    assert code == 0 and "DONE · change #" in reply and "ANALYSIS · NVDA" in reply, reply[:300]
    assert len(reply) <= notify.MAX_LEN
    assert "AI maliyeti ·" in reply
    path = drive.find_card("NVDA")
    before = (len(fake.calls), len(src.calls), path.read_bytes(), db.execute("SELECT count(*) FROM runs").fetchone())
    code, saved = commands.run(["card", "NVDA"])
    assert code == 0 and "Drive:" in saved
    assert saved.split("\nDrive:")[0] in reply
    for expected in ("Şirketler", "Teknoloji", SHOWN["why"], "because of U1", "Yeni tez",
                     "BAĞIMSIZ AI DENETİMİ", "Rakamlar · Geçti", "Tez ve okuma · Geçti",
                     "https://karar.truecost.lol/#/hisse/NVDA", *THESIS["reasons"], *THESIS["breaks"]):
        assert expected in saved
    assert before == (len(fake.calls), len(src.calls), path.read_bytes(), db.execute("SELECT count(*) FROM runs").fetchone())


def test_annual_eight_only_and_missing_eps_is_not_explained_by_guessing():
    annual = {"end": "2026-09-03", "operating_margin": .7459, "capital_return": .6772, "current_ratio": 3.31}
    comparison = {"annual": [{"end": "2025-09-03"}, annual], "ttm": None, "debt_state": "net_cash",
                  "conversion_3y": .6111, "growth": [{"years": 5, "eps": .7062}, {"years": 1, "eps": 0},
                                                    {"years": 3, "revenue": 1.0465, "eps": None}]}
    data = {"comparison": comparison, "measures": {"capital_return": {"value": .184}}, "price": {
        "as_of": "2026-12-16", "price": 100, "pe": 11.17, "peg": .8, "fcf_yield_latest": .0607, "fcf_yield": .0202}}
    text = kpis.summary(data)
    assert text.count("•") == 8
    for expected in ("Mali yıl · 3 Eylül 2026", "Gelir büyümesi %104,65", "Hisse başına kâr büyümesi Hesaplanamadı",
                     "Faaliyet kâr marjı %74,59", "sermaye getirisi %67,72", "3 tam mali yıl) %61,11", "Net nakit",
                     "Fiyat tarihi 16 Aralık 2026", "F/K 11,17×", "FCF getirisi %6,07"):
        assert expected in text
    assert not any(v in text for v in ("PEG", "%18,40", "3,31", "70,62", "2,02", "negatif"))
    data["price"]["price"] = 0
    assert "F/K Hesaplanamadı" in kpis.summary(data)


def test_ttm_missing_cells_are_not_filled_from_annual_or_grading():
    c = {"annual": [{"end": "2025-12-31", "capital_return": .4}], "debt_state": "negative_fcf",
         "ttm": {"end": "2026-09-30", "operating_margin": -.1}, "conversion_ttm": .7,
         "conversion_3y": 0, "growth": [{"years": 3, "eps": 0}]}
    text = kpis.summary({"comparison": c, "price": {"pe": 19.5}})
    for expected in ("Son 12 ay · 30 Eylül 2026", "Negatif FCF", "marjı −%10,00", "sermaye getirisi Hesaplanamadı",
                     "büyümesi %0,00", "3 tam mali yıl) %0,00", "F/K Hesaplanamadı"):
        assert expected in text
    c.update(debt_state=None, debt_years=0)
    assert "0,00 yıl" in kpis.summary({"comparison": c})
    assert "kapsamı dışında" in kpis.summary({"out_of_scope": "bank"})


def entry(day, data, thesis):
    return (f"\n## {day} · fundamental · agent_3\n" + card._block(data)
            + "### Summary\nSummary\n### Thesis\n" + thesis + "\n### What changed\n...")


def test_review_on_older_card_keeps_dated_research_and_skips_user_notes():
    old = entry("2025-10-01", {"moat": SHOWN}, ai.thesis_text(THESIS))
    data = {"grade": "mid", "thesis_stage": "review", "thesis_check": {"status": "watch", "reason": "Check again"},
            "price": {"as_of": "2026-12-15", "price": 80, "pe": 8},
            "measures": {"margin": {"why": {"answer": "Higher costs"}}},
            "warnings": [{"code": "U1", "detail": "Closed item"}, {"code": "U2", "name": "data_check",
                          "detail": "Check debt", "answer": "Two different totals"}],
            "company_audit": "partial", "audits": [{"audit": "reading", "result": "not_found"}]}
    review = entry("2026-12-17", data, "Unchanged — see the original.")
    note = "\n## 2026-12-18 · note · user\nWarning U1 closed: done\n### Thesis\nprivate note\n"
    text = old + review + note
    report = kpis.report(text, {}, data, "TEST")
    for expected in ("Analiz · 17 Aralık 2026", "Orta", "dönem karşılaştırması henüz yok", "F/K 8,00×",
                     "Buffett soruları · 1 Ekim 2025", SHOWN["why"], "YATIRIM TEZİ · 1 Ekim 2025",
                     THESIS["breaks"][2], "İzlemede", "Gerekçe denetimde doğrulanmadı", "Higher costs", "U2 data_check", "Check debt",
                     "Two different totals", "Genel sonuç · Kısmi", "Tez ve okuma · Doğrulanamadı"):
        assert expected in report
    assert not any(v in report for v in ("private note", "Closed item", SHOWN["quote"], "Check again"))  # no audit trail: not a fact
    reopened = text + "\n## 2026-12-19 · note · user\nWarning U1 reopened"
    assert "Closed item" in kpis.report(reopened, {}, data, "TEST")


def test_audit_rejection_and_missing_thesis_are_explicit():
    data = {"moat": dict(SHOWN, rejected=True, status="none"), "company_audit": "fail", "unverified": "yes",
            "audits": [{"audit": "figure", "result": "fail", "items": [
                {"id": "debt", "verdict": "fail", "reason": "Incorrect total"}]}]}
    text = kpis.report(entry("2026-01-01", data, "Not written yet"), {}, data, "TEST")
    assert "Teknoloji (doğrulanmamış iddia)" in text and "Denetçi kanıtı reddetti" in text
    assert "Kayıtlı tez yok" in text and "Denetçi itirazı" in text and "Incorrect total" in text
    data["moat"] = dict(SHOWN, kind="none", status="none", evidence_check="no_claim")
    assert "Tespit edilemedi" in kpis.report(entry("2026-01-01", data, "Not written yet"), {}, data, "TEST")


def test_long_reply_keeps_every_character_even_for_emoji_and_long_lines():
    original = "DONE · change #7\n" + ("📊" * 5000) + ("\n\nLong warning line." * 500) + "\nSell question?"
    parts = re.split(r"\n\n(?=\(\d+/\d+\)\n)", commands._company_reply(original))
    assert len(parts) > 2
    for n, part in enumerate(parts, 1):
        assert part.startswith(f"({n}/{len(parts)})\n")
        assert len(part.encode("utf-16-le")) // 2 <= notify.MAX_LEN
    assert "".join(p.split("\n", 1)[1] for p in parts) == original
    assert commands._company_reply("x" * 4096) == "x" * 4096


def test_long_card_and_confirmed_analysis_keep_end_of_report_and_questions(db, monkeypatch):
    from agents.analysis import ask

    question = "Please supply the missing figure."
    monkeypatch.setattr(ask, "request", lambda *args, **kwargs: question)
    monkeypatch.setattr(stocks, "SOURCES", FixtureSources())
    thesis = dict(THESIS, reasons=["Long reason " * 450 + "end of reason."])
    FakeAI(handler(thesis=thesis)).install(monkeypatch)
    code, reply = commands.run(["analyze", "NVDA", "--yes"])
    assert code == 0 and "DONE · change #" in reply and reply.endswith(question)
    code, saved = commands.run(["card", "NVDA"])
    assert code == 0 and question not in saved
    for text in (reply, saved):
        assert text.startswith("(1/") and commands.CUT not in text
        assert "end of reason." in text and THESIS["breaks"][-1] in text and "BAĞIMSIZ AI DENETİMİ" in text


def test_saved_analysis_survives_rendering_error_without_retry(db, monkeypatch):
    monkeypatch.setattr(stocks, "SOURCES", FixtureSources())
    FakeAI(handler()).install(monkeypatch)

    def fail(*args):
        raise ValueError("unreadable")

    monkeypatch.setattr(kpis, "report", fail)
    code, reply = commands.run(["analyze", "NVDA", "--yes"])
    assert code == 0 and "Saved, but KPI summary unavailable" in reply
    assert db.execute("SELECT count(*) FROM card_entries WHERE record='fundamental'").fetchone()[0] == 1
    assert "okunamadı" in commands.run(["card", "NVDA"])[1]


def test_the_fcf_yield_shows_its_own_period_ttm_first_then_the_fiscal_year():
    base = {"comparison": {"annual": [{"end": "2026-01-31"}]}, "price": {
        "as_of": "2026-12-16", "price": 100, "pe": 30, "fcf_yield_latest": .0117}}
    fy = {**base, "price": {**base["price"], "fcf_window": {"latest_end": "2026-01-31", "latest_basis": "fy"}}}
    assert "• Düzeltilmiş FCF getirisi %1,17 (31 Ocak 2026 mali yılı)" in kpis.summary(fy)
    ttm = {**base, "price": {**base["price"], "fcf_window": {"latest_end": "2026-10-31", "latest_basis": "ttm"}}}
    assert "• Düzeltilmiş FCF getirisi %1,17 (31 Ekim 2026 itibarıyla son 12 ay)" in kpis.summary(ttm)
    for window in ({}, {"latest_end": None, "latest_basis": None}, {"latest_end": "2026-01-31", "latest_basis": "quarter"}):
        text = kpis.summary({**base, "price": {**base["price"], "fcf_window": window}})   # an older card: no period invented
        assert "• Düzeltilmiş FCF getirisi %1,17\n" in text + "\n" and "mali yılı" not in text.split("FCF getirisi")[1]
    assert "Güncel düzeltilmiş" not in kpis.summary(fy)
