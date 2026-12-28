"""The message: Turkish, plain text, short lines, one Telegram message.

Plain text on purpose: it must be sent with no parse mode, so no character has to be escaped, and a source's address is a link
by itself. When the text is too long, detail is left out in fixed steps; an address is never cut in half."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from shared import clock
from shared.radar.digest import words
from shared.radar.digest.options import Options

VERDICT = {
    "ok": "✅ Sistem çalıştı",
    "partial": "⚠️ Sistem kısmen çalıştı",
    "unverified": "❔ Tarama var, planlı saatler doğrulanamıyor",
    "down": "❌ Sistem bugün çalışmadı",
    "unknown": "❔ Sistemin çalışıp çalışmadığı bilinmiyor",
}
SLOT_STATES = (("complete", "tamam"), ("partial", "yarım"), ("failed", "başarısız"), ("missing", "kayıt yok"),
               ("interrupted", "kesildi"), ("not_attempted", "denenmedi"), ("in_progress", "sürüyor"), ("unknown", "bilinmiyor"))
REASONS = {
    "cap": "sayfa sınırı doldu", "guard": "çok fazla yeni adres, hiçbiri okunmadı", "no_cookie": "giriş çerezi yok",
    "blocked": "site engelledi", "fail_streak": "üst üste üç sayfa okunamadı", "other_source_stopped": "diğer kaynak turu durdurdu",
    "fetch_error": "ağ hatası", "not_a_sitemap": "site haritası okunamadı", "http_error": "site hata döndürdü",
    "parse_error": "sayfa çözümlenemedi", "body_not_found": "yazı metni bulunamadı", "item_failures": "bazı sayfalar okunamadı",
    "internal_error": "program hatası", "interrupted": "program kesildi", "pass_stopped": "tur erken bitti",
}
FAMILY_FROM = {"supply": "arzdan", "demand": "talepten", "inventory": "stoktan"}
STAGES = {"summary": "özet", "companies": "şirket listesi"}
GROUPS = (("company", "Şirket"), ("sector", "Sektör"), ("macro", "Makro"), ("theme", "Tema"), ("region", "Bölge"))


def length(text: str) -> int:
    """As Telegram counts it: UTF-16 units."""
    return len(text.encode("utf-16-le")) // 2


def _day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d.%m")


def _clock(stamp: str) -> str:
    return clock.local(clock.parse_utc(stamp)).strftime("%d.%m %H:%M")


@dataclass(frozen=True)
class Level:
    quotes: bool = True
    developments: int | None = None     # None = as many as were found (`radar.digest.top`)
    signals: int = 3            # lines per signal block
    topics: int = 4             # commodities listed
    detail: bool = True         # mechanism and "look into" lines, second source


LEVELS = (Level(), Level(quotes=False), Level(quotes=False, signals=2, topics=3),
          Level(quotes=False, signals=1, topics=3, detail=False), Level(quotes=False, developments=3, signals=1, topics=3, detail=False))


def _system(digest) -> list[str]:
    c = digest.collection
    out = [VERDICT[c.verdict]]
    states = " · ".join(f"{c.slots[key]} {label}" for key, label in SLOT_STATES if c.slots[key])
    if c.expected:
        out.append(f"Planlı tarama: {c.expected} beklenen → {states}")
    else:
        out.append("Planlı tarama saati henüz gelmedi.")
    if c.unlabelled:
        seen = " · ".join(f"{c.passes[key]} {label}" for key, label in SLOT_STATES if c.passes[key])
        out.append(f"Saat etiketi olmayan kayıtlar var ({seen}); hangi saate ait oldukları bilinmiyor.")
    for name, state, reason in list(dict.fromkeys(c.reasons))[:3]:
        label = dict(SLOT_STATES).get(state, state)
        out.append(f"• {name}: {label}" + (f" — {REASONS.get(reason, reason)}" if reason else ""))
    notes = [f"{c.cut} kesik" if c.cut else "", f"{c.old} eski tarihli" if c.old else "",
             f"{c.undated} tarihsiz" if c.undated else ""]
    sources = ", ".join(f"{name} {n}" for name, n in c.by_source.items())
    line = f"Yeni yazı: {c.new}" + (f" ({sources})" if len(c.by_source) > 1 else "")
    out.append(line + "".join(f" · {n}" for n in notes if n))
    if not c.new and not c.read_something:
        out.append("Bu “haber yok” demek değil: tarama sonucu yok.")
    if c.analysable:
        if not c.analysed and not c.enrich_on:
            out.append("Analiz: kapalı (AI zenginleştirme).")
        else:
            out.append(f"Analiz: {c.analysed}/{c.analysable}" + (f" · {c.analysis_failed} başarısız" if c.analysis_failed else ""))
    if c.ai_paused_until:
        out.append(f"AI kotası beklemede ({_clock(c.ai_paused_until)}'e kadar).")
    problems = [f"{n} {STAGES[stage]} {'başarısız' if state == 'failed' else 'bekliyor'}"
                for (stage, state), n in sorted(c.processing.items())]
    if problems:
        out.append("İşleme: " + ", ".join(problems))
    if c.failed_runs:
        out.append("Hata veren iş: " + ", ".join(f"{job} ×{n}" for job, n in sorted(c.failed_runs.items())))
    last = f" (son: {_clock(c.synced_at)})" if c.synced_at else ""
    if not c.sync_on:
        out.append(f"Senkron kapalı{last}: sayfa güncel olmayabilir.")
    elif c.sync_stale:
        out.append(f"⚠️ Senkron eski{last or ' (hiç tamamlanmadı)'}.")
    if c.quiet_hours:
        out.append(f"⚠️ {c.quiet_hours} saattir yeni yazı yok.")
    if digest.previous_failed:
        out.append("⚠️ Dünkü özet teslim edilemedi.")
    return out


def _topic(topic) -> str:
    events = "olay ?" if topic.events is None else f"{topic.events}{'+' if topic.events_partial else ''} olay"
    mark = {"new": " ▲yeni", "up": " ▲", "down": " ▼"}.get(topic.change, "")
    if topic.change in ("up", "down"):
        mark += f" (ort. {words.number(topic.usual, 1)})"
    return f"{topic.label} {topic.articles} yazı · {events}{mark}"


def _topics(digest, level: Level) -> list[str]:
    groups = digest.topics.groups
    if not groups:
        return []
    out = ["", "📊 GÜNDEM"]
    out += [f"• {_topic(t)}" for t in groups.get("commodity", [])[:level.topics]]
    for key, title in GROUPS:
        if key in groups:
            shown = [t for t in groups[key] if t.change][:2]
            shown += [t for t in groups[key] if t not in shown][:max(2 - len(shown), 0)]
            out.append(f"{title}: " + "; ".join(_topic(t) for t in shown))
    if digest.collection.new and not digest.topics.compared_days:
        out.append("Önceki günlerle karşılaştırma için yeterli veri yok.")
    return out


def _source(source) -> str:
    return f"↳ #{source.article_id} {source.site}" + (f": {source.url}" if source.url else "")


def _developments(digest, level: Level) -> list[str]:
    found, c = digest.findings, digest.collection
    out = []
    shown = found.developments[:level.developments]
    if shown:
        out += ["", f"🔎 İNCELENMEYE DEĞER {len(shown)} GELİŞME", "(“Nasıl” genel kuraldır, ölçüm değil. “Çelişen” yoksa analiz",
                "edilen yazılarda karşı bilgi bulunmadı.)"]
        for n, item in enumerate(shown, 1):
            out += ["", f"{n}) {item.title}"]
            if level.quotes and item.quote:
                out.append(f"“{item.quote}”")
            if item.who:
                out.append(f"Aktaran: {item.who}")
            out.append(f"Neden: {item.why}")
            if level.detail:
                out.append(f"Nasıl: {item.how}")
            out.append(f"Güven: {item.confidence}" + (f" — {', '.join(item.doubts)}" if item.doubts else ""))
            if level.detail:
                out.append(f"Bak: {item.check}")
            more = f" (+{item.articles - 1} yazı)" if item.articles > 1 else ""
            out += [_source(s) + more for s in item.sources[:1]]
            out += [f"Çelişen: {text}" for text in item.against]
            if item.counter:
                out.append(_source(item.counter))
        hidden = found.hidden + len(found.developments) - len(shown)
        if hidden > 0:
            out += ["", f"+{hidden} gelişme daha eşiği geçti (burada yok)."]
    elif c.new:
        out += ["", "🔎 GELİŞMELER",
                "Analiz olmadığı için gelişme seçilemedi." if not c.analysed else "Analiz edilen yazılarda eşiği geçen gelişme yok."]
    if found.headlines:
        out += ["", "📄 ANALİZ EDİLMEMİŞ BAŞLIKLAR", "(kelimeyle seçildi; önemi değerlendirilmedi)"]
        for title, source in found.headlines[:None if level.developments is None else max(level.developments - len(shown), 0)]:
            out += [f"• {title}", _source(source)]
    return out


def _signals(digest, level: Level) -> list[str]:
    found, n = digest.findings, level.signals
    out = []
    if found.closes:
        out.append("Gözlenen kapanış:")
        for label, close, change, day, old in found.closes[:n + 1]:
            moved = "" if change is None else f" ({'+' if change >= 0 else '−'}%{words.number(abs(change), 1)})"
            out.append(f"• {label} {words.number(close)}{moved} · {_day(day)}" + (" · ESKİ" if old else ""))
    if found.moves:
        out.append("Yazıda bildirilen fiyat hareketi:")
        out += [f"• {name} {arrow}" + (f" {value}" if value else "") + f" (#{article})"
                for name, arrow, value, article in found.moves[:n]]
    if found.pressure:
        out.append("Fiyata baskı: arz · talep · stok (kural; birbirine eklenmez):")
        for name, columns in found.pressure[:n + 1]:
            out.append(f"• {name}: " + ", ".join(
                f"{FAMILY_FROM[f]} {'çelişkili ↑↓' if len(arrows) > 1 else arrows} ({count} olay)"
                for f, (arrows, count) in sorted(columns.items(), key=lambda kv: list(FAMILY_FROM).index(kv[0]))))
    listed = {item.quote: number for number, item in enumerate(digest.findings.developments[:level.developments], 1) if item.quote}
    for title, rows in (("Tahmin:", found.forecasts), ("İddia (doğrulanmadı):", found.allegations)):
        if rows:
            out.append(title)
            for who, quote, article in rows[:n]:
                above = next((number for text, number in listed.items() if text.startswith(quote.rstrip("…"))), None)
                out.append(f"• {who}: " + (f"yukarıdaki {above}. gelişme" if above else f"“{quote}” (#{article})"))
    if found.hypotheses:
        out.append("Varsayım (test edilmedi):")
        for arrow, text in (("↑", "üretenler lehine, kullananlar aleyhine"), ("↓", "kullananlar lehine, üretenler aleyhine")):
            names = list(dict.fromkeys(name for name, direction in found.hypotheses if direction == arrow))
            if names:
                out.append(f"• Baskı {arrow} ({', '.join(names[:n + 1])}): {text} olabilir")
    if not out:
        return []
    return ["", "📈 SİNYALLER", *out]


def _unknowns(digest) -> list[str]:
    c, found = digest.collection, digest.findings
    out = []
    if c.verdict in ("down", "unknown"):
        out.append("Günün haber tablosu bilinmiyor.")
    elif not c.complete_picture:
        out.append("Eksik tarama var; gündem eksik olabilir.")
    elif c.slots["unknown"]:
        out.append("Planlı taramaların hepsinin yapıldığı doğrulanamıyor.")
    if c.analysed and found.unanalysed:
        out.append(f"{found.unanalysed} yazı analiz edilmedi.")
    if len(c.by_source) == 1:
        out.append("Tüm yazılar tek yayıncıdan; bağımsız doğrulama yok.")
    if found.developments or found.pressure:
        out.append("Fiyat etkisi ölçülmedi; baskı yönü genel kuraldır.")
    return ["", "❓ BELİRSİZ", *(f"• {line}" for line in out)] if out else []


def _footer(options: Options) -> list[str]:
    base = options.page_url
    return ["", f"🔗 Radar: {base}", f"🩺 Sistem: {base}#/saglik", "Al/sat önerisi değildir."]


def _text(digest, options: Options, level: Level) -> tuple[list[str], list[str]]:
    w = digest.window
    start, end = clock.local(w.start), clock.local(w.end)
    head = [f"📰 GÜNLÜK HABER ÖZETİ · {_day(w.day)}.{w.day[:4]}", f"{start:%d.%m %H:%M} → {end:%d.%m %H:%M} (TSİ)", ""]
    body = head + _system(digest) + _topics(digest, level) + _developments(digest, level) + _signals(digest, level) + _unknowns(digest)
    return body, _footer(options)


def render(digest, options: Options) -> str:
    for level in LEVELS:
        body, footer = _text(digest, options, level)
        text = "\n".join(body + footer)
        if length(text) <= options.max_length:
            return text
    note = "… (kısaltıldı)"
    while body and length("\n".join([*body, note, *footer])) > options.max_length:
        body.pop()                              # whole lines only: an address is kept or left out
    return "\n".join([*body, note, *footer])
