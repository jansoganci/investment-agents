"""Presentation-only regression tests: saved card entries and SQLite, no provider or network calls."""
import sqlite3

from agents.analysis import card
from shared.commands import kpis


def _entry(day, data, thesis="Unchanged"):
    return (f"\n## {day} · fundamental · agent_3\n" + card._block(data)
            + "### Summary\nSummary\n### Thesis\n" + thesis + "\n### What changed\n...")


def test_report_keeps_saved_thesis_and_distinguishes_tracking_thesis_and_audit():
    thesis = ("Why it is owned:\n1. Reason one\n2. Reason two\n3. Reason three\n"
              "What would break it:\n1. Break one\n2. Break two\n3. Break three")
    old = {"grade": "mid", "lynch_type": "cyclical", "thesis_status": "watch"}
    new = {"grade": "solid", "lynch_type": "cyclical", "thesis_status": "watch",
           "company_audit": "partial",
           "thesis_check": {"status": "watch", "model_status": "intact",
                            "kept": True, "verified": False, "reason": "Unverified change"},
           "comparison": {"ttm": {"end": "2026-10-25", "operating_margin": .66}},
           "price": {"as_of": "2026-12-18", "price": 100, "pe": 15},
           "warnings": [{"code": "U1", "detail": "Debt increased", "answer": "Unconfirmed explanation"}],
           "audits": [{"audit": "figure", "result": "pass", "checked": ["debt"]},
                      {"audit": "reading", "result": "not_found",
                       "checked": ["U1", "thesis_reason:1", "thesis_break:1"],
                       "items": [{"id": "U1", "verdict": "not_found"},
                                 {"id": "thesis_reason:1", "verdict": "not_found"}]}]}
    raw = _entry("2026-12-17", old, thesis) + _entry("2026-12-20", new)
    raw += "\n## 2026-12-20 · note · user\nPrivate note\n"
    report = kpis.report(raw, {"company": "Example", "status": "candidate"}, new, "TEST")
    for expected in ("İzleme durumu · Aday", "Tez durumu · İzlemede", "Denetim · Kısmi",
                     "DEĞERLEME · Fiyat tarihi 18 Aralık 2026", "Unconfirmed explanation · doğrulanmadı",
                     "Reason one · doğrulanmadı", "Reason two · denetlenmedi", "Break one",
                     "Break two · denetlenmedi", "Break three", "Gerekçe denetimde doğrulanmadı",
                     "Kalite · Orta → Sağlam", "Lynch tipi · Döngüsel (değişmedi)",
                     "Tez durumu · İzlemede (değişmedi)", "Rakamlar · Geçti",
                     "Tez ve okuma · Doğrulanamadı", "Decision Desk (son yayın)"):
        assert expected in report
    assert "Unverified change" not in report and "Private note" not in report
    assert report.index("FİNANSAL GÖSTERGELER") < report.index("UYARILAR") < report.index("YATIRIM TEZİ")


def test_audit_missing_and_failure_are_explicit_and_no_old_status_is_invented():
    first = {"company_audit": "skipped"}
    out = kpis.report(_entry("2026-12-20", first), {}, first, "TEST")
    for expected in ("Tez durumu · Veri yok", "Rakamlar · Yapılmadı",
                     "Tez ve okuma · Yapılmadı", "İlk temel analiz"):
        assert expected in out
    latest = {"company_audit": "fail", "grade": "weak", "unverified": "yes",
              "audits": [{"audit": "figure", "result": "fail",
                          "items": [{"id": "debt", "verdict": "fail", "reason": "Incorrect total"}]}]}
    out = kpis.report(_entry("2026-12-17", first) + _entry("2026-12-20", latest), {}, latest, "TEST")
    assert "Denetim · Başarısız" in out and "Incorrect total" in out
    assert "Kalite · Karşılaştırılabilir kayıt yok" in out


def test_warning_marks_use_only_explicit_current_reading_verdicts():
    data = {"warnings": [{"code": "U1", "answer": "A"}, {"code": "U2", "answer": "B"},
                         {"code": "U3", "answer": "C"}],
            "measures": {"margin": {"why": {"answer": "D"}}},
            "audits": [{"audit": "figure", "result": "pass", "checked": ["U3"]},
                       {"audit": "reading", "result": "fail", "checked": ["U1", "U2", "M:margin"],
                        "items": [{"id": "U2", "verdict": "fail"}, {"id": "M:margin", "verdict": "not_found"}]}]}
    text = kpis._warnings("", data)
    assert "\nA\n" in text and "B · ⚠️ denetçi reddetti" in text
    assert "C · denetlenmedi" in text and "D · doğrulanmadı" in text


def test_analysis_cost_reads_only_current_run_and_discloses_unknown_or_estimated():
    with sqlite3.connect(":memory:") as conn:
        conn.execute("CREATE TABLE ai_calls (run_id INTEGER, cost_usd REAL, estimated INTEGER)")
        conn.executemany("INSERT INTO ai_calls VALUES (?, ?, ?)",
                         [(1, 10, 0), (2, .1, 0), (2, .025, 1), (3, None, 0), (3, .1, 0), (4, .05, 0)])
        out = kpis.analysis_cost(conn, 2)
        assert "$0,1250" in out and "2 kayıtlı çağrı" in out and "tahmini" in out
        assert "$0,0500" in kpis.analysis_cost(conn, 4) and "kayıtlı token" in kpis.analysis_cost(conn, 4)
        assert "Tam tutar bilinmiyor" in kpis.analysis_cost(conn, 3)
        assert "Kayıt yok" in kpis.analysis_cost(conn, 99)
