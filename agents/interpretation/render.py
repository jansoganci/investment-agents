"""The answer as I read it, in Turkish: the news, then the interpretation, then what was not found and how it was searched."""

from __future__ import annotations

from agents.interpretation import prompts
from agents.interpretation.ask import Result

KIND = {prompts.FORECAST: "tahmin", prompts.OPINION: "görüş"}


def _news(r: Result) -> list[str]:
    head = {prompts.YES: "HABERLER NE DİYOR", prompts.PARTLY: "HABERLER NE DİYOR (soruyu kısmen cevaplıyor)",
            prompts.NO: "SORUYU CEVAPLAMAYAN AMA YAKIN HABERLER"}[r.answerable]
    out = ["", head]
    for c in r.claims:
        view = f" ({KIND[c['kind']]}: {c['holder']})" if c["kind"] in KIND else ""
        out += [f"[{c['id']}] {c['statement']}{view}", f"    “{c['quote']}”", f"    {c['source']}, {c['day']} · {c['url']}"]
    if r.conflicts:
        out += ["", "HABERLER BURADA FARKLI ŞEYLER SÖYLÜYOR (hangisinin doğru olduğuna karar verilmedi)"]
        days = {c["id"]: c["day"] for c in r.claims}
        out += ["• " + " ↔ ".join(f"[{n}] {days[n]}" for n in group) for group in r.conflicts]
    return out


def _interpretation(r: Result) -> list[str]:
    out = ["", "AGENT 5'İN YORUMU (haber değil, çıkarım)"]
    if not r.interpretation:
        return out + ["Yorum yok: bu haberlerden dayanağı olan bir sonuç çıkmadı."]
    for item in r.interpretation:
        out += [f"• {item['text']}", f"    Dayanak: {' '.join(f'[{n}]' for n in item['based_on'])}", f"    Yanlışlar: {item['wrong_if']}"]
    return out


def _how(r: Result) -> list[str]:
    period = f"{r.since or r.archive.get('from') or '?'} – {r.until or r.archive.get('to') or '?'}"
    out = ["", "NASIL ARANDI",
           f"Dönem: {period}. Arşiv: {r.archive.get('posts', 0)} haber, {r.archive.get('from')} – {r.archive.get('to')}.",
           f"{len(r.searches)} arama, {r.matched} eşleşme; {len(r.sifted)} haberin kısası, {len(r.read)} haberin tamamı okundu."]
    if r.matched > len(r.sifted):
        out.append(f"{r.matched - len(r.sifted)} eşleşmeye sınır yüzünden bakılmadı.")
    if r.related > len(r.read):
        out.append(f"İlgili olabilecek {r.related - len(r.read)} haber daha var, tamamı okunmadı.")
    if cut := sum(p["shortened"] for p in r.read):
        out.append(f"{cut} haberin yalnız bir bölümü okunabildi.")
    if r.dropped_claims:
        out.append(f"{len(r.dropped_claims)} iddia kontrolden geçmediği için çıkarıldı.")
    if r.dropped_items:
        out.append(f"{len(r.dropped_items)} yorum kurallara uymadığı için çıkarıldı.")
    out.append("Aramanın her haberi bulduğu garanti değildir.")
    tokens = f"{sum((c['input'] or 0) + (c['output'] or 0) for c in r.calls):,}".replace(",", ".")
    return out + [f"Model: {r.model}, {len(r.calls)} çağrı, {tokens} token."]


def lines(r: Result) -> list[str]:
    out = [f"Soru: {r.question}"]
    if r.answerable == prompts.NO:
        out += ["", "Haberlerde bu sorunun cevabı yok."]
    if r.claims:
        out += _news(r)
    elif r.read:
        out += ["", "En yakın bulunan haberler:"] + [f"• {p['title']} ({p['source']}, {p['day']}) {p['url']}" for p in r.read[:3]]
    if r.answerable != prompts.NO:
        out += _interpretation(r)
    if r.missing:
        out += ["", "HABERLERDE BULUNAMAYAN", r.missing]
    return out + _how(r)
