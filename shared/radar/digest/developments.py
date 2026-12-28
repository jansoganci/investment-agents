"""The developments worth a look, and what kind of signal each thing is. Rules only: no model is asked.

A development is one stored event with something new in the digest day. Its place comes from what it says (a supply, demand
or inventory driver, its cause, whether it happened, who says it), not from how often it was written about: repetition adds
at most 2 points. Without analysis there is no development, only headlines picked by words, and they are called that."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from agents.eye import report as eye
from shared import clock
from shared.radar import aliases, events, extract, impacts
from shared.radar.digest import source, words
from shared.radar.digest.topics import current_claims
from shared.radar.evidence import supported
from shared.radar.wording import CONTRADICTED

MIN_SCORE = 3                               # below this an event is not put forward; the list is never padded
PER_COMMODITY = 2
STRONG_CAUSES = ("disruption", "regulation_trade", "quota", "geopolitics", "monetary")
ARROW = {"positive": "↑", "negative": "↓"}

# effect (its words) → how it reaches money. General rules, not measurements.
MECHANISM = {
    "supply_down": "arz azalır → diğer koşullar aynıysa fiyatta yukarı baskı",
    "supply_up": "arz artar → diğer koşullar aynıysa fiyatta aşağı baskı",
    "demand_up": "talep artar → diğer koşullar aynıysa fiyatta yukarı baskı",
    "demand_down": "talep azalır → diğer koşullar aynıysa fiyatta aşağı baskı",
    "inventory_down": "stok azalır → tampon daralır, fiyatta yukarı baskı",
    "inventory_up": "stok artar → tampon genişler, fiyatta aşağı baskı",
    "input_cost_up": "girdi maliyeti artar → fiyata yansıtılamazsa marj daralır",
    "input_cost_down": "girdi maliyeti azalır → fiyat korunursa marj genişler",
    "selling_price_up": "satış fiyatı artar → hacim aynıysa gelir artar",
    "selling_price_down": "satış fiyatı düşer → hacim aynıysa gelir azalır",
    "pricing_power_up": "fiyatlama gücü artar → marj korunabilir",
    "pricing_power_down": "fiyatlama gücü azalır → marj baskı görebilir",
    "capex_up": "yatırım artar → ek kapasite gecikmeli gelir",
    "capex_down": "yatırım azalır → ileride arz kısıtı oluşabilir",
}
BY_CAUSE = {
    "monetary": "faiz/para politikası → dolar ve emtia talebi kanalı (yönü metinde yok)",
    "geopolitics": "tedarik yolları ve risk primi kanalı (yönü metinde yok)",
    "regulation_trade": "kural değişikliği → ticaret akışı ve maliyet (yönü metinde yok)",
}
STATUS_TEXT = {"planned": "planlanan, henüz olmadı", "forecast": "tahmin", "allegation": "iddia, doğrulanmadı",
               "capacity": "kapasite bilgisi, üretim değil", "unconfirmed": "gerçekleştiği belirtilmiyor",
               "hypothesis": "metinde söylenmiyor, çıkarım"}


@dataclass
class Source:
    article_id: int
    site: str
    url: str | None


@dataclass
class Development:
    title: str
    score: int
    quote: str | None
    who: str | None                         # who says it, as the post writes it
    why: str                                # what it can touch
    how: str                                # the mechanism
    confidence: str                         # düşük | orta
    doubts: list
    against: list                           # what speaks the other way
    counter: "Source | None"                # the source of the opposite report, when another event is that
    check: str                              # what to look into next
    sources: list
    articles: int
    commodity: str | None = None
    event: str = ""
    opposite: str | None = None             # the event shown here as the other side; it takes no place of its own


@dataclass
class Findings:
    developments: list = field(default_factory=list)
    hidden: int = 0                         # events that passed the bar and are neither listed nor shown as an opposite
    headlines: list = field(default_factory=list)       # (title, Source) of unanalysed posts, picked by words
    unanalysed: int = 0
    moves: list = field(default_factory=list)           # reported price moves: (name, arrow, value, article id)
    pressure: list = field(default_factory=list)        # (name, {family: (arrows, events)})
    forecasts: list = field(default_factory=list)       # (who, quote, article id)
    allegations: list = field(default_factory=list)     # (who, quote, article id)
    hypotheses: list = field(default_factory=list)      # (name, arrow): one confirmed column pushes one way
    closes: list = field(default_factory=list)          # (label, close, change %, date, old)


def _commodities(claim: dict) -> list[str]:
    """The commodities whose own measure the claim is about (one that is only exposed or named is not)."""
    return [s["key"].split(":", 1)[1] for s in claim["subjects"]
            if s["type"] == "commodity" and supported(s, claim["reasons"]) and s.get("counted") is not False
            and impacts.own(s)]


RELATION = {"subtype": "alt ürün", "input": "girdi", "derivative": "türev"}


PERIOD = {"previous_day": "önceki güne göre", "previous_week": "önceki haftaya göre", "previous_month": "önceki aya göre",
          "previous_quarter": "önceki çeyreğe göre", "previous_period": "süresi belirsiz döneme göre",
          "year_earlier": "geçen yıla göre",
          "year_to_date": "yıl başından bu yana", "forecast": "tahmine göre", "plan": "plana göre"}


def _limited(name: str, claim: dict, measured: bool = False) -> str:
    """The commodity's Turkish name, with the grade and the market the claim is about: each is a thing of its own. `measured`
    = it labels a change, so the period it is compared with is part of the name too: a weekly and a yearly one are two."""
    limits = []
    if claim.get("product"):
        limits.append(words.clean(claim["product"], 30))
    if place := impacts.market(claim):
        limits.append(words.clean(aliases.REGIONS.get(place, ((), (place.title(),)))[1][0], 30))
    if measured and (period := PERIOD.get(claim.get("compared_to"))):
        limits.append(period)
    return f"{words.commodity(name)} ({', '.join(limits)})" if limits else words.commodity(name)


NOT_SAID_AS_DONE = ("forecast", "allegation", "hypothesis")


def _happened(claim: dict) -> bool:
    """Stated as fact and as done, and not worded as something expected or rumoured."""
    return claim["state"] == "happened" and claim["attribution"] == "fact" and impacts.status(claim) not in NOT_SAID_AS_DONE


def _planned(claim: dict) -> bool:
    return claim["state"] in ("planned", "proposed") and impacts.status(claim) not in NOT_SAID_AS_DONE


def _driver(claim: dict) -> str | None:
    """'up' or 'down' price pressure of a claim that is a confirmed supply, demand or inventory driver."""
    if (claim["kind"] != "driver" or claim["effect"] not in impacts.PRESSURE or impacts.status(claim) != "confirmed"
            or claim.get("product") or CONTRADICTED & set(claim["reasons"])):
        return None
    return impacts.PRESSURE[claim["effect"]]


def _sides(claim: dict) -> list[tuple]:
    """(commodity, market, comparison): what a driver's direction is said of. Other markets or periods contradict nothing."""
    compared = claim.get("compared_to")
    if compared == extract.UNSTATED:                # not known to be the same period as any other: it opposes nothing
        compared = f"{compared} #{claim['id']}"
    return [(name, impacts.market(claim), compared) for name in _commodities(claim)]


def _opposed(claims: list[dict]) -> set[tuple]:
    """(commodity, market, comparison) these claims push both ways."""
    seen: dict = {}
    for claim in claims:
        if direction := _driver(claim):
            for side in _sides(claim):
                seen.setdefault(side, set()).add(direction)
    return {side for side, directions in seen.items() if len(directions) > 1}


def _stated(claims: list[dict]) -> list[dict]:
    """The claims the text says. A concluded one (extract.v3 `reading` = inferred) is a hypothesis: it earns nothing."""
    return [c for c in claims if c.get("reading") != "inferred"]


def _score(claims: list[dict], articles: int, contested: bool) -> int:
    said, score = _stated(claims), 0
    if any(c["effect"] in impacts.PRESSURE and _commodities(c) and not c.get("product") for c in said):
        score += 3
    elif any(c["effect"] not in (None, "none") for c in said):
        score += 2
    score += 2 * any(c["cause"] in STRONG_CAUSES for c in said)
    if any(_happened(c) for c in said):
        score += 2
    elif any(_planned(c) for c in said):
        score += 1
    score += 2 if any(c["source_class"] == "primary" for c in said) else any(c["source_class"] == "secondary" for c in said)
    score += any(c["value_text"] for c in said)
    score += contested
    score += min(articles - 1, 2)           # repetition is never more than this
    score -= 2 * all(c["verdict"] == "flagged" for c in claims)
    return score


def _lead(claims: list[dict]) -> dict:
    def rank(c):
        return (c.get("reading") != "inferred", c["kind"] == "driver", c["effect"] not in (None, "none"), c["verdict"] == "accepted",
                _happened(c), c["source_class"] == "primary", -c["id"])
    return max(claims, key=rank)


def _why(lead: dict, claims: list[dict]) -> str:
    names = list(dict.fromkeys(_limited(n, c) for c in claims for n in _commodities(c)))[:2]
    firms = list(dict.fromkeys(words.clean(s["name"], 30) for c in claims for s in c["subjects"]
                               if s["type"] == "company" and supported(s, c["reasons"]) and s.get("counted") is not False))[:2]
    parts = []
    if names:
        parts.append(f"{', '.join(names)} fiyatı → üretici ve kullanıcı marjı")
    if firms:
        parts.append(f"{', '.join(firms)} faaliyeti")
    if parts:
        return "; ".join(parts)
    if lead["cause"] == "monetary":
        return "faiz ve dolar koşulları; emtia talebi ve şirket finansmanı"
    return "etkilenen varlık metinde net değil"


def _how(lead: dict, claims: list[dict]) -> str:
    effect = lead["effect"] if lead["effect"] in MECHANISM else next((c["effect"] for c in claims if c["effect"] in MECHANISM), None)
    if effect:
        return MECHANISM[effect]
    cause = lead["cause"] if lead["cause"] in BY_CAUSE else next((c["cause"] for c in claims if c["cause"] in BY_CAUSE), None)
    return BY_CAUSE.get(cause, "metinde mekanizma belirtilmemiş")


def _check(lead: dict) -> str:
    status = impacts.status(lead)
    if status == "allegation":
        return "Resmî teyit var mı?"
    if status == "forecast":
        return "Tahmin hangi varsayıma dayanıyor, tutmazsa ne olur?"
    if status == "planned":
        return "Karar ne zaman kesinleşir, kapsamı ne?"
    if lead["cause"] in ("disruption", "weather", "labour"):
        return "Ne kadar sürecek, toplam arzın kaçta kaçı etkileniyor?"
    if lead["cause"] in ("regulation_trade", "quota"):
        return "Yürürlük tarihi ve muafiyetler ne?"
    if lead["cause"] == "geopolitics":
        return "Fiziksel akış gerçekten kesildi mi, alternatif yol var mı?"
    if lead["cause"] == "monetary":
        return "Piyasa bunu zaten fiyatlamış mı?"
    if lead["effect"] and lead["effect"].startswith(("demand", "inventory")):
        return "Aynı eğilim başka veride de görülüyor mu, geçici mi?"
    return "Birincil kaynaktan doğrula."


def _doubts(lead: dict, claims: list[dict], sites: set) -> list[str]:
    out = []
    status = impacts.status(lead)
    if status in STATUS_TEXT:
        out.append(STATUS_TEXT[status])
    if lead.get("product"):
        kind = RELATION.get(lead.get("product_relation"), RELATION["subtype"])
        out.append(f"yalnız {words.clean(lead['product'], 40)} ({kind}) için, ana emtiaya taşınmaz")
    if len(sites) == 1:
        out.append("tek yayıncı")
    if any(c["verdict"] == "flagged" for c in claims):
        out.append("kod uyarısı var")
    if not any(c["source_name"] for c in claims):
        out.append("kimin söylediği yazmıyor")
    return out


def _confidence(lead: dict) -> str:
    """Never "high": one newsletter confirms nothing independently."""
    low = impacts.confidence(lead) == "low" or impacts.status(lead) in NOT_SAID_AS_DONE
    return "düşük" if low else "orta"


def _events_of(conn, window, articles) -> list[tuple]:
    """(event id, its current claims, the claim ids new in this window) for every event with news."""
    today = {a.id for a in articles}
    members = events.memberships(conn)
    mine = {c["id"] for c in current_claims(conn, sorted(today))}
    wanted = {event: ids for event, ids in members.items() if mine & set(ids)}
    if not wanted:
        return []
    every = sorted({i for ids in wanted.values() for i in ids})
    article_ids = [r[0] for r in conn.execute(
        f"SELECT DISTINCT article_id FROM radar_claims WHERE id IN ({','.join('?' * len(every))})", every)]
    by_id = {c["id"]: c for c in current_claims(conn, article_ids)}
    out = []
    for event, ids in wanted.items():
        claims = [by_id[i] for i in ids if i in by_id and (window.end >= source.moment(by_id[i]["article_saved"]))]
        claims = [c for c in claims if c["kind"] in events.EVENT_KINDS and c["attribution"] != "opinion"]
        if claims and any(c["id"] in mine for c in claims):
            out.append((event, claims, {c["id"] for c in claims if c["id"] in mine}))
    return out


def _rank(conn, window, articles, sites: dict, out: Findings, top: int) -> None:
    found = _events_of(conn, window, articles)
    everything = [c for _, claims, _ in found for c in claims]
    across = _opposed(everything)
    built = []
    for event, claims, new in found:
        inside = _opposed(claims)
        fresh = [c for c in claims if c["id"] in new]
        lead = _lead(fresh)
        ids = sorted({c["article_id"] for c in claims}, key=lambda i: (i != lead["article_id"], -i))
        score = _score(claims, len({c["article_id"] for c in fresh}), bool(inside))
        if score < MIN_SCORE:
            continue
        against = [f"{words.commodity(n)}: yazılar iki yönü de gösteriyor"
                   for n in sorted({side[0] for side in inside})]
        mine = {(n, _driver(c)) for c in claims if _driver(c) for n in _sides(c)}
        counter = other_side = None
        for other_event, others, _ in found:
            if other_event == event:
                continue
            opposite = next((c for c in others if _driver(c) for n in _sides(c)
                             if n in across and n not in inside and any(m == n and d != _driver(c) for m, d in mine)), None)
            if opposite and opposite["article_id"] in sites:
                against.append(f"ters yönde haber: {words.clean(opposite['article_title'], 60)}")
                counter, other_side = Source(opposite["article_id"], *sites[opposite["article_id"]]), other_event
                break
        if any(CONTRADICTED & set(c["reasons"]) for c in claims):
            against.append("bir iddiada metin ile sınıflandırma uyuşmuyor")
        doubts = _doubts(lead, claims, {sites[i][0] for i in ids if i in sites})
        commodities = _commodities(lead) or [n for c in claims for n in _commodities(c)]
        item = Development(
            title=words.clean(lead["article_title"], 90) or "(başlıksız)", score=score,
            quote=words.clean(lead["quote"], 140) if lead["quote"] else None,
            who=(words.clean(lead["source_name"], 30) + (" (birincil)" if lead["source_class"] == "primary" else ""))
            if lead["source_name"] else None,
            why=_why(lead, _stated(claims) or claims), how=_how(lead, _stated(claims) or claims), confidence=_confidence(lead), doubts=doubts,
            against=against[:2], counter=counter, check=_check(lead), event=event, opposite=other_side,
            sources=[Source(i, sites[i][0], sites[i][1]) for i in ids[:2] if i in sites],
            articles=len(ids), commodity=commodities[0] if commodities else None)
        built.append((score, max(c["article_saved"] for c in fresh), event, item))
    built.sort(key=lambda b: (b[0], b[1], b[2]), reverse=True)
    used: dict = {}
    folded: set = set()                     # events already shown as another one's opposite
    for *_, item in built:
        if item.event in folded:
            continue
        if item.commodity and used.get(item.commodity, 0) >= PER_COMMODITY:
            continue
        used[item.commodity] = used.get(item.commodity, 0) + 1
        out.developments.append(item)
        if item.opposite:
            folded.add(item.opposite)
        if len(out.developments) == top:
            break
    shown = {item.event for item in out.developments}
    out.hidden = sum(item.event not in shown and item.event not in folded for *_, item in built)


# words of a headline or summary that usually mean something moved supply, demand or rules; only to pick unanalysed posts
HEADLINE_WORDS = tuple(re.compile(r"\b(?:" + p + ")") for p in (
    r"grev|kesinti|durdur|kapat|kapan|strike|outage|halt|suspend", r"yaptırım|ambargo|yasak|sanction|ban\b|embargo",
    r"kota|tarife|gümrük|vergi|quota|tariff|duty", r"faiz|fed\b|merkez bankası|interest rate",
    r"opec|arz|üretim|supply|output|production", r"stok|talep|inventor|stockpile|demand",
    r"savaş|saldırı|çatışma|war\b|attack|conflict"))


def _headlines(conn, window, articles, sites, out: Findings, room: int) -> None:
    answered = {article_id for article_id, created in conn.execute(
        "SELECT article_id, created_at FROM radar_enrichments WHERE status = 'ok'") if created <= clock.utc_iso(window.end)}
    left = [a for a in articles if a.id not in answered]
    out.unanalysed = len(left)
    scored = []
    for article in left:
        text = f"{article.title} {article.sentence or ''}".replace("İ", "i").replace("I", "ı").casefold()
        english = (article.sentence or "").casefold()
        hits = sum(bool(p.search(text) or p.search(english)) for p in HEADLINE_WORDS)
        title = words.clean(article.title, 90)
        if hits and title and title != words.ADVICE_HIDDEN:
            scored.append((hits, article.id, title))
    for _, article_id, title in sorted(scored, key=lambda s: (-s[0], -s[1]))[:room]:
        out.headlines.append((title, Source(article_id, *sites[article_id])))


def _signals(conn, window, articles, out: Findings) -> None:
    claims = current_claims(conn, [a.id for a in articles])
    member_of = {claim: event for event, ids in events.memberships(conn).items() for claim in ids}
    moves: dict = {}
    pressure: dict = {}
    for claim in claims:
        status = impacts.status(claim)
        names = _commodities(claim)
        if claim["attribution"] == "opinion" or claim["kind"] == "opinion":
            continue
        if (status == "confirmed" and claim["kind"] == "observation" and claim["metric"] == "price" and len(names) == 1
                and claim["change"] in ("up", "down", "unchanged") and not CONTRADICTED & set(claim["reasons"])):
            label = _limited(names[0], claim, measured=True)
            value = words.clean(claim["value_text"], 20) or None        # two different figures are never folded into one
            moves[(label, claim["change"], value or "")] = (label, {"up": "↑", "down": "↓"}.get(claim["change"], "→"), value,
                                                            claim["article_id"])
        if direction := _driver(claim):
            for name in names:
                label = _limited(name, claim, measured=True)
                apart = direction if claim.get("compared_to") == extract.UNSTATED else ""     # a line a direction
                entry = pressure.setdefault((label, apart), {}).setdefault(claim["effect"].rsplit("_", 1)[0], (set(), set()))
                entry[0].add(direction)
                entry[1].add(member_of.get(claim["id"], f"claim:{claim['id']}"))
        if status in ("forecast", "allegation") and claim["quote"]:
            row = (words.clean(claim["source_name"], 30) or "kaynak adı yok", words.clean(claim["quote"], 100), claim["article_id"])
            target = out.forecasts if status == "forecast" else out.allegations
            if row[1] not in [r[1] for r in target]:
                target.append(row)
    valued = {key[:2] for key in moves if key[2]}
    out.moves = [moves[key] for key in sorted(moves) if key[2] or key[:2] not in valued]
    for (name, _), families in sorted(pressure.items(), key=lambda kv: (-sum(len(e[1]) for e in kv[1].values()), kv[0])):
        columns = {f: ("".join(ARROW[d] for d in sorted(found, reverse=True)), len(ids)) for f, (found, ids) in families.items()}
        out.pressure.append((name, columns))
    said = {(name, family, arrows) for name, columns in out.pressure for family, (arrows, _) in columns.items()}
    for name, columns in out.pressure:                       # no hypothesis where the same label also points the other way
        out.hypotheses += [(name, arrows) for family, (arrows, _) in columns.items() if arrows in ARROW.values()
                           and (name, family, "↓" if arrows == "↑" else "↑") not in said]


def _closes(conn, window, options, out: Findings) -> None:
    day = window.end.astimezone(clock.LOCAL).date()
    for label, symbol in options.prices.items():
        rows = conn.execute("SELECT date, close FROM prices_effective WHERE symbol = ? AND date <= ? AND close IS NOT NULL "
                            "ORDER BY date DESC LIMIT 2", (symbol, day.isoformat())).fetchall()
        if not rows:
            continue
        last, close = rows[0]
        change = (close / rows[1][1] - 1) * 100 if len(rows) > 1 and rows[1][1] else None
        old = (day - day.fromisoformat(last)).days > 4
        out.closes.append((label, close, change, last, old))


def find(conn, window, articles, options) -> Findings:
    out = Findings()
    sites = {a.id: (eye.site_name(a.site), words.link(a.url)) for a in articles}
    known = sorted({r[0] for r in conn.execute("SELECT DISTINCT article_id FROM radar_claims")} - set(sites))
    for article_id, url, site in conn.execute(
            f"SELECT id, url, site FROM articles WHERE id IN ({','.join('?' * len(known))})", known) if known else ():
        sites[article_id] = (eye.site_name(site), words.link(url))
    _rank(conn, window, articles, sites, out, options.top)
    _headlines(conn, window, articles, sites, out, max(options.top - len(out.developments), 0))
    _signals(conn, window, articles, out)
    _closes(conn, window, options, out)
    return out
