"""The eight saved indicators and research behind a company card. No model or network calls."""

from __future__ import annotations

import math
from datetime import date

from agents.analysis import card
from agents.analysis.ai import saved_thesis_claims
from shared.export.allowlist import iso_day, valid_close

MISSING = "Veri yok"
MONTHS = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
GRADES = {"solid": "Sağlam", "mid": "Orta", "weak": "Zayıf", "unclear": "Belirsiz"}
TYPES = {"cyclical": "Döngüsel", "fast_grower": "Hızlı büyüyen", "slow_grower": "Yavaş büyüyen",
         "unprofitable": "Zarar eden", "stalwart": "İstikrarlı", "unclear": "Belirsiz"}
STATES = {"candidate": "Aday", "watching": "İzlemede", "archived": "Arşivde"}
CUSTOMERS = {"businesses": "Şirketler", "consumers": "Tüketiciler", "governments": "Kamu kurumları", "mixed": "Karma"}
KINDS = {"brand": "Marka", "switching_cost": "Geçiş maliyeti", "network": "Ağ etkisi", "cost_advantage": "Maliyet avantajı",
         "scale": "Ölçek", "licence": "Lisans", "technology": "Teknoloji", "none": "Tespit edilemedi"}
EVIDENCE = {"no_claim": "Kalıcı avantaj iddiası yok", "rejected": "Denetçi kanıtı reddetti",
            "no_quote": "Alıntı yok", "quote_mismatch": "Alıntı raporda bulunamadı",
            "audit_error": "Denetim hatası", "unconfirmed": "Doğrulanamadı", "supported": "Denetim ve rakamlar destekliyor",
            "figures_missing_support": "Rakamlar desteklemiyor", "shown": "Rapor ve rakamlar destekliyor",
            "claimed": "Rakamlar desteklemiyor", "none": "Kanıt bulunamadı"}
AUDITS = {"pass": "Geçti", "not_found": "Doğrulanamadı", "partial": "Kısmi", "error": "Hata",
          "fail": "Başarısız", "skipped": "Yapılmadı"}


def _day(value):
    if not iso_day(value):
        return MISSING
    d = date.fromisoformat(value)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def _number(x, unit="%"):
    if type(x) not in (int, float) or not math.isfinite(x):
        return "Hesaplanamadı"
    value = f"{abs(x):.2%}"[:-1] if unit == "%" else f"{abs(x):.2f}"
    value = value.replace(".", ",")
    return ("−" if x < 0 else "") + (f"%{value}" if unit == "%" else f"{value}{unit}")


def _fcf_period(window):
    """The period of the latest FCF yield, from the card's own fcf_window: the last 4 quarters (TTM) or the fiscal year."""
    end, basis = (window or {}).get("latest_end"), (window or {}).get("latest_basis")
    if not iso_day(end) or basis not in ("ttm", "fy"):
        return ""
    return f" ({_day(end)} itibarıyla son 12 ay)" if basis == "ttm" else f" ({_day(end)} mali yılı)"


def summary(data):
    """Use comparison periods only. A missing TTM cell stays missing even when a fiscal value exists."""
    if data.get("out_of_scope"):
        return f"Finansal karşılaştırma kapsamı dışında · {data['out_of_scope']}"
    c = data.get("comparison") or {}
    annual = c.get("annual") or []
    ttm = c.get("ttm")
    latest = ttm or (annual[-1] if annual else None)
    lines = ["📊 FİNANSAL GÖSTERGELER"]
    if latest:
        growth = next((r for r in c.get("growth") or [] if r.get("years") == 3), {})
        debt = {"net_cash": "Net nakit", "negative_fcf": "Negatif FCF"}.get(
            c.get("debt_state"), _number(c.get("debt_years"), " yıl"))
        period = "Son 12 ay" if ttm else "Mali yıl"
        lines.extend([
            f"{period} · {_day(latest.get('end'))}",
            "Büyüme · 3 yıllık bileşik",
            f"• Gelir büyümesi {_number(growth.get('revenue'))}",
            f"• Hisse başına kâr büyümesi {_number(growth.get('eps'))}",
            "Kârlılık ve sermaye",
            f"• Faaliyet kâr marjı {_number(latest.get('operating_margin'))}",
            f"• Vergi sonrası sermaye getirisi {_number(latest.get('capital_return'))}",
            "Nakit ve borç",
            f"• Nakit dönüşümü (3 tam mali yıl) {_number(c.get('conversion_3y'))}",
            f"• Net borç / 3 yıllık ortalama düzeltilmiş FCF · {debt}",
        ])
    else:
        lines.append("Bu kartta dönem karşılaştırması henüz yok.")

    p = data.get("price") or {}
    if not iso_day(p.get("as_of")) or not valid_close(p.get("price")):
        p = {}
    if p or latest:
        lines.extend([f"Değerleme · Fiyat tarihi {_day(p.get('as_of'))}",
                      f"• F/K {_number(p.get('pe'), '×')}",
                      f"• Düzeltilmiş FCF getirisi {_number(p.get('fcf_yield_latest'))}{_fcf_period(p.get('fcf_window'))}"])
    return "\n".join(lines)


def _research(entries, data):
    # A later review usually says "Unchanged". User notes must never supply thesis text or a moat.
    thesis = moat = None
    for entry in reversed(entries):
        if not thesis:
            section = entry["body"].partition("\n### Thesis\n")[2].partition("\n### ")[0].strip()
            if section and not section.startswith(card.THESIS_NONE):
                thesis = entry["date"], saved_thesis_claims(section)
        if not moat:
            block = data if entry is entries[-1] else card._yaml_of(entry["body"])
            saved = block.get("moat")
            if saved:
                moat = entry["date"], saved
        if thesis and moat:
            break
    return thesis, moat


def _moat(saved):
    title = "🏰 REKABET AVANTAJI · Buffett soruları"
    if not saved:
        return title + "\nKartta kayıtlı değerlendirme yok."
    day, m = saved
    kind = KINDS.get(m.get("kind"), MISSING)
    evidence = "rejected" if m.get("rejected") else m.get("evidence_check") or m.get("status")
    if m.get("kind") != "none" and (m.get("status") != "shown" or evidence in ("rejected", "unconfirmed", "audit_error")):
        kind += " (doğrulanmamış iddia)"
    return "\n".join([f"{title} · {_day(day)}",
                      "Müşterileri kimler?", CUSTOMERS.get(m.get("customer"), MISSING),
                      "Kalıcı rekabet avantajı var mı?", kind,
                      "Rakiplerin müşterileri kazanmasını ne zorlaştırıyor?", m.get("why") or MISSING,
                      "Kanıt durumu · " + EVIDENCE.get(evidence, MISSING)])


def _thesis(saved, data):
    lines = ["💡 YATIRIM TEZİ"]
    if saved and saved[1]:
        day, claims = saved
        lines[0] += " · " + _day(day)
        lines.append("Bu şirketi neden portföyümüzde bulundurmak isteyebiliriz?")
        lines.extend(f"{n}. {v}" for n, v in enumerate(claims["reasons"], 1))
        lines.append("\n🚨 YATIRIM TEZİNİ NE BOZAR?")
        lines.extend(f"{n}. {v}" for n, v in enumerate(claims["breaks"], 1))
    else:
        lines.append("Tez metni ayrıştırılamadı." if saved else "Kayıtlı tez yok.")
    check = data.get("thesis_check") or {}
    if data.get("thesis_stage") == "new":
        lines.append("Yeni tez · Sonraki dönem kontrolü henüz yapılmadı.")
    elif check or data.get("thesis_status"):
        status = check.get("status") or data.get("thesis_status")
        state = {"watch": "İzlemede", "intact": "Sağlam", "broken": "Bozuldu"}.get(status, MISSING)
        lines.append(f"Tez kontrolü · {state}" + (f" · Koşul {check['point']}" if check.get("point") else ""))
        if check.get("reason"):
            lines.append(check["reason"])
    elif saved:
        lines.append("Son analizde tez kontrolü kaydı yok.")
    return "\n".join(lines)


def _answer(item):
    prefix = "Genel risk · " if item.get("kind") == "general_risk" else ""
    return prefix + item["answer"]


def _warnings(text, data):
    closed = card.closed_warnings(text)
    lines = []
    for w in data.get("warnings") or []:
        code = w.get("code")
        if code in closed:
            continue
        lines.append(f"• {code or ''} {w.get('name', '')} · {w.get('detail') or MISSING}")
        if w.get("answer"):
            lines.append(_answer(w))
    for name, item in (data.get("measures") or {}).items():
        why = item.get("why") or {}
        if why.get("answer"):
            lines.append(f"• {name} · {_answer(why)}")
    return "⚠️ UYARILAR VE VERİ KONTROLLERİ\n" + "\n".join(lines) if lines else ""


def _audit(data):
    lines = ["🛡 BAĞIMSIZ AI DENETİMİ", "Genel sonuç · " + AUDITS.get(data.get("company_audit"), "Kayıt yok")]
    if data.get("unverified") == "yes":
        lines.append("⚠️ Doğrulanmadı · Denetçi itirazı var.")
    for a in data.get("audits") or []:
        name = {"figure": "Rakamlar", "reading": "Tez ve okuma"}.get(a.get("audit"), a.get("audit"))
        lines.append(f"• {name} · " + ("Hata" if a.get("error") else AUDITS.get(a.get("result"), MISSING)))
        for item in a.get("items") or []:
            if item.get("verdict") == "fail":
                lines.append(f"  {item.get('id')} · {item.get('reason') or MISSING}")
    return "\n".join(lines)


def report(text, stock, data, ticker):
    """Render the latest fundamental entry plus its dated research, including on pre-series cards."""
    entries = [e for e in card.entries(text) if e["record"] == "fundamental"]
    if not entries:
        raise ValueError("No fundamental entry")
    day = entries[-1]["date"]
    source = data.get("source") or {}
    grade = data.get("grade") or stock.get("grade")
    kind = data.get("lynch_type") or stock.get("lynch_type")
    header = [f"🔍 {ticker} · {stock.get('company') or ''}".rstrip(),
              f"Kalite sınıfı · {GRADES.get(grade, MISSING)}" + (f" ({grade})" if grade else ""),
              f"Lynch tipi · {TYPES.get(kind, kind or MISSING)}",
              f"Durum · {STATES.get(stock.get('status'), MISSING)}",
              f"Analiz · {_day(day)}",
              f"Finansal dönem · {_day(source.get('period_end'))}" + (f" · {source['report']}" if source.get("report") else "")]
    thesis, moat = _research(entries, data)
    link = "🔗 Decision Desk"
    if data.get("comparison"):
        link += " · 23 gösterge ve finansal geçmiş"
    parts = ["\n".join(header), summary(data), _moat(moat), _thesis(thesis, data),
             _warnings(text, data), _audit(data), f"{link}\nhttps://karar.truecost.lol/#/hisse/{ticker}"]
    return "\n\n".join(p for p in parts if p)
