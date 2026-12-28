"""Three made-up days, built with the program's own parts (the Eye's scan records, the price table, the run log) and with
claims and events stored as the enrichment would store them. No post, company or number here is real."""

import hashlib
import json
from datetime import datetime, timedelta, timezone

from agents.eye import scanlog
from agents.eye.sites import SITES
from shared import clock
from shared.radar.digest import delivery
from tests.radar.helpers import article, radar_settings, tag

DAY = "2026-12-27"
NOW = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)          # 21:00 in Istanbul
EMTIA = {"emtia": SITES["emtia"]}


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment given in Istanbul time."""
    return datetime(2026, 12, day, hour, minute, tzinfo=clock.LOCAL).astimezone(timezone.utc)


class Clock:
    """The program's clock, set by the scenario while it writes."""

    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch

    def set(self, moment: datetime | None):
        self.monkeypatch.setattr(clock, "now_utc", (lambda: moment) if moment else lambda: datetime.now(timezone.utc))


def switches(monkeypatch, *, enrich_on=True, sync_on=True):
    """`radar.enrich` and `radar.sync` as they would be on a day when both run."""
    radar_settings(monkeypatch, monthly_max_usd=10,
                   enrich={"enabled": enrich_on, "executor": "api", "since": "2026-12-01"})
    from shared import config
    real = config.settings

    def patched():
        data = real()
        return {**data, "radar": {**data["radar"], "sync": {**data["radar"]["sync"], "enabled": sync_on}}}
    monkeypatch.setattr(config, "settings", patched)


def scan(db, run_id, slot: str | None, *, day: int = 27, fail: str | None = None, results: tuple = ()):
    """One recorded pass of Emtia Defteri. `results`: what became of each new address; `fail`: the sitemap was unreadable."""
    log = scanlog.ScanLog(db, EMTIA, run_id=run_id, triggered_by="scheduled" if slot else "unknown", slot=slot)
    log.start("emtia")
    if fail:
        log.discovery_failed("emtia", fail)
        return
    urls = [f"https://www.emtiadefteri.com/tarama-{day}-{slot}-{n}/" for n in range(len(results))]
    log.discovered("emtia", http_status=200, urls=urls, new=urls)
    for url, result in zip(urls, results):
        log.item("emtia", url, result)
    log.close()


def job(db, name: str, moment: datetime, status: str = "ok") -> int:
    cursor = db.execute("INSERT INTO runs (job, started_at, ended_at, status) VALUES (?, ?, ?, ?)",
                        (name, clock.utc_iso(moment), clock.utc_iso(moment), status))
    db.commit()
    return cursor.lastrowid


def post(db, n, body, *, day: int = 27, hour: int = 9, title: str, tags=(), companies=(), cut=False):
    stamp = clock.utc_iso(at(day, hour))
    article(db, n, body=body, title=title, tags=tags, companies=companies, cut=cut, published=stamp, created=stamp,
            sentence="A made-up sentence.", url=f"https://www.emtiadefteri.com/ornek-{n}/")


def close(db, symbol: str, day: int, value: float):
    db.execute("INSERT INTO prices (symbol, date, close, adj_close, currency, source, created_at) VALUES (?, ?, ?, ?, 'USD', "
               "'yahoo', 'x')", (symbol, f"2026-12-{day}", value, value))
    db.commit()


def tags(db):
    for name, english in (("Bakır", "copper"), ("Nikel", "nickel"), ("Alüminyum", "aluminium"), ("Petrol", "crude oil"),
                          ("Doğal Gaz", "natural gas"), ("Altın", "gold"), ("Buğday", "wheat")):
        tag(db, name, "commodity", maps_to=english)
    tag(db, "Kurgu Madencilik", "company", us=0)
    tag(db, "Çin", "region")
    tag(db, "Enerji", "sector", maps_to="Energy")


def claim(quote, **changes):
    base = {"kind": "driver", "attribution": "fact", "state": "happened", "effect": "supply_down", "cause": "disruption",
            "metric": "supply_volume", "change": "down", "source_name": None, "source_class": "none", "value_text": None,
            "anchor": None, "country": None, "quote": quote}
    return {**base, **changes}


def analyse(db, answers: dict, moment: datetime, same: dict | None = None):
    """Stored claims and events, written as rows: the digest reads tables, so these days do not depend on the model contract
    (test_pipeline.py runs the real enrichment). Every article with a text counts as analysed; `same` maps a passage to the
    passage whose event it joins."""
    stamp, events_of = clock.utc_iso(moment), {}
    rows = db.execute("SELECT id, full_text FROM articles WHERE text_missing = 0 AND created_at > ? ORDER BY id",
                      (clock.utc_iso(moment - timedelta(hours=24)),)).fetchall()
    for article_id, body in rows:
        enrichment = db.execute(
            "INSERT INTO radar_enrichments (article_id, input_hash, prompt_version, schema_version, status, article_kind, "
            "created_at) VALUES (?, ?, 2, 2, 'ok', 'driver', ?)", (article_id, f"h{article_id}", stamp)).lastrowid
        found = answers.get(body)
        if found is None:
            continue
        subjects = [{**s, "key": f"{s['type']}:{s['name'].lower().replace(' ', '-') if s['type'] == 'company' else s['name']}",
                     "evidence": "quote", "counted": True} for s in found["subjects"]]
        reasons = found.get("reasons", [])
        columns = {**{k: v for k, v in found.items() if k not in ("subjects", "reasons")}, "enrichment_id": enrichment,
                   "article_id": article_id, "ref": "c1", "subjects": json.dumps(subjects, ensure_ascii=False), "quote_start": 0,
                   "verdict": "flagged" if reasons else "accepted", "reasons": json.dumps(reasons), "created_at": stamp}
        claim_id = db.execute(f"INSERT INTO radar_claims ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                              tuple(columns.values())).lastrowid
        if found["kind"] not in ("driver", "statement") or found["attribution"] == "opinion":
            continue
        if joined := events_of.get((same or {}).get(body)):
            event, relation = joined, "development"
        else:
            event, relation = "ev_" + hashlib.sha256(f"{article_id}:{claim_id}".encode()).hexdigest()[:20], "first"
            db.execute("INSERT INTO radar_events (event_id, first_article_id, created_at) VALUES (?, ?, ?)",
                       (event, article_id, stamp))
        events_of[body] = event
        db.execute("INSERT INTO radar_event_claims (event_id, claim_id, relation, decided_by, created_at) "
                   "VALUES (?, ?, ?, 'code', ?)", (event, claim_id, relation, stamp))
    db.commit()


def subjects(*commodities, companies=()):
    return ([{"type": "commodity", "name": name, "role": "subject"} for name in commodities]
            + [{"type": "company", "name": name, "role": "direct"} for name in companies])


def said(quote, commodity, **changes):
    """A claim of one made-up passage about one commodity."""
    return claim(quote, **{"subjects": subjects(commodity), **changes})


def earlier_days(db, clocks, *, per_day: int):
    """Seven covered days with a little copper news, so that today's attention can be compared."""
    for day in range(20, 27):
        clocks.set(at(day, 13))
        scan(db, job(db, "eye", at(day, 13)), "13:00", day=day)
        clocks.set(None)
        for n in range(per_day):
            post(db, day * 10 + n, "Kısa bir not.", day=day, title=f"Eski not {day}-{n}", tags=["Bakır"])


# --- 1. a normal market day -----------------------------------------------------------------------------------------------

STRIKE = "Kurgu Madencilik, Örnek sahasında bakır üretimini grev nedeniyle 10 gün durdurdu."
STRIKE_MORE = "Örnek sahasındaki grev yüzünden günlük 450 ton bakır kaybı yaşandığı açıklandı."
QUOTA = "Endonezya hükümetinin 2027 için nikel üretim kotasını yüzde 15 azaltmayı planladığı bildirildi."
STOCKS = "Londra depolarındaki alüminyum stokları bu hafta yüzde 4 geriledi."
MOVE = "Bakır fiyatı Londra'da yüzde 1,2 düşerek tonu 9.000 dolara geriledi."
OUTLOOK = "Örnek Bank, gelecek yıl küresel petrol talebinin zayıflayacağını tahmin ediyor."
CHINA = "Çin'in bakır ithalatı kasım ayında yüzde 8 arttı."


def normal(db, monkeypatch):
    clocks = Clock(monkeypatch)
    switches(monkeypatch)
    tags(db)
    earlier_days(db, clocks, per_day=1)
    for slot, hour in (("07:00", 7), ("13:00", 13), ("20:00", 20)):
        clocks.set(at(27, hour))
        scan(db, job(db, "eye", at(27, hour)), slot)
    clocks.set(None)
    post(db, 1, STRIKE, title="Kurgu Madencilik bakır üretimini durdurdu", tags=["Bakır"], companies=["Kurgu Madencilik"])
    post(db, 2, STRIKE_MORE, hour=13, title="Örnek sahasında kayıp büyüyor", tags=["Bakır"], companies=["Kurgu Madencilik"])
    post(db, 3, QUOTA, title="Endonezya nikel kotasını kısmayı planlıyor", tags=["Nikel"])
    post(db, 4, STOCKS, title="Alüminyum stoklarında gerileme", tags=["Alüminyum"])
    post(db, 5, MOVE, hour=13, title="Bakırda gün içi geri çekilme", tags=["Bakır"])
    post(db, 6, OUTLOOK, hour=13, title="Petrol talebi için zayıflama beklentisi", tags=["Petrol", "Enerji"])
    post(db, 7, CHINA, hour=19, title="Çin bakır ithalatı arttı", tags=["Bakır", "Çin"])
    post(db, 8, "Haftanın takvimi.", hour=19, title="Haftalık veri takvimi")
    post(db, 9, "", hour=19, title="Abonelere özel nikel notu", tags=["Nikel"], cut=True)
    analyse(db, {
        STRIKE: said(STRIKE, "copper", subjects=subjects("copper", companies=["Kurgu Madencilik"]), anchor="Örnek",
                            country="Chile", source_name="Kurgu Madencilik", source_class="primary", value_text="10 gün"),
        STRIKE_MORE: said(STRIKE_MORE, "copper", anchor="Örnek", country="Chile", value_text="450 ton"),
        QUOTA: said(QUOTA, "nickel", state="planned", cause="quota", source_name="Endonezya hükümeti",
                           source_class="primary", country="Indonesia", value_text="yüzde 15"),
        STOCKS: said(STOCKS, "aluminium", effect="inventory_down", cause="other", metric="inventory",
                            value_text="yüzde 4"),
        MOVE: said(MOVE, "copper", kind="observation", effect="none", cause=None, metric="price", value_text="yüzde 1,2"),
        OUTLOOK: said(OUTLOOK, "crude oil", attribution="forecast", state="forecast", effect="demand_down",
                             cause="other", metric="demand_volume", source_name="Örnek Bank", source_class="secondary"),
        CHINA: said(CHINA, "copper", effect="demand_up", cause="other", metric="demand_volume", change="up",
                           country="China", value_text="yüzde 8"),
    }, at(27, 20, 30), same={STRIKE_MORE: STRIKE})
    job(db, "radar-sync", at(27, 20, 40))
    for symbol, before, last in (("BZ=F", 71.0, 71.9), ("HG=F", 4.52, 4.47), ("DX-Y.NYB", 104.1, 104.0)):
        close(db, symbol, 25, before)
        close(db, symbol, 26, last)


# --- 2. a day of a large geopolitical event --------------------------------------------------------------------------------

HALT = "Kurgu Boğazı'nda petrol tankeri geçişleri askeri gerilim nedeniyle tamamen durdu."
HALT_AGAIN = "Kurgu Boğazı'nda petrol tankerlerinin geçemediği armatörlerce de doğrulandı."
HALT_THIRD = "Kurgu Boğazı'ndaki petrol trafiği gün boyu kapalı kaldı."
LNG_STOP = "Kurgu Boğazı üzerinden yapılan doğal gaz sevkiyatı da askıya alındı."
RESUMED = "Bir armatör, petrol tankerlerinin kuzey kanalından yeniden yüklemeye başladığını ve arzın arttığını açıkladı."
SANCTION = "Bloğun, ham petrol ihracatına yeni yaptırım ve fiyat tavanı önerdiği açıklandı."
CLAIMED = "Yerel basın, bir buğday yükleme limanının saldırıda kapandığını ve sevkiyatın azaldığını iddia etti."
GOLD = "Altın ons fiyatı güvenli liman talebiyle yüzde 2,1 yükseldi."
TARGET = "Örnek Bank, boğaz kapalı kalırsa petrolün 95 dolara çıkabileceğini tahmin ediyor."
RATES = "Merkez Bankası, gerilim nedeniyle politika faizini sabit tuttuğunu açıkladı."


def geopolitical(db, monkeypatch):
    clocks = Clock(monkeypatch)
    switches(monkeypatch)
    tags(db)
    earlier_days(db, clocks, per_day=1)
    for slot, hour in (("07:00", 7), ("13:00", 13), ("20:00", 20)):
        clocks.set(at(27, hour))
        scan(db, job(db, "eye", at(27, hour)), slot)
    clocks.set(None)
    post(db, 1, HALT, hour=7, title="Kurgu Boğazı'nda tanker geçişleri durdu", tags=["Petrol", "Enerji"])
    post(db, 2, HALT_AGAIN, hour=7, title="Armatörler duruşu doğruladı", tags=["Petrol"])
    post(db, 3, HALT_THIRD, hour=13, title="Boğazda trafik gün boyu kapalı", tags=["Petrol"])
    post(db, 4, LNG_STOP, hour=13, title="Gaz sevkiyatı da askıda", tags=["Doğal Gaz", "Enerji"])
    post(db, 5, RESUMED, hour=19, title="Kuzey kanalından yükleme yeniden başladı", tags=["Petrol"])
    post(db, 6, SANCTION, hour=13, title="Ham petrole yeni yaptırım önerisi", tags=["Petrol"])
    post(db, 7, CLAIMED, hour=13, title="Buğday limanı için saldırı iddiası", tags=["Buğday"])
    post(db, 8, GOLD, hour=19, title="Altında güvenli liman hareketi", tags=["Altın"])
    post(db, 9, TARGET, hour=19, title="Petrolde senaryo: boğaz kapalı kalırsa", tags=["Petrol"])
    post(db, 10, RATES, hour=19, title="Merkez Bankası faizi sabit tuttu")
    halt = {"cause": "geopolitics", "anchor": "Kurgu Boğazı"}
    analyse(db, {
        HALT: said(HALT, "crude oil", **halt, source_name="Kıyı Güvenliği", source_class="primary"),
        HALT_AGAIN: said(HALT_AGAIN, "crude oil", **halt),
        HALT_THIRD: said(HALT_THIRD, "crude oil", **halt),
        LNG_STOP: said(LNG_STOP, "natural gas", **halt),
        RESUMED: said(RESUMED, "crude oil", effect="supply_up", change="up", **halt, source_name="Bir armatör",
                             source_class="secondary"),
        SANCTION: said(SANCTION, "crude oil", state="proposed", cause="regulation_trade", source_name="Blok sözcüsü",
                              source_class="primary"),
        CLAIMED: said(CLAIMED, "wheat", attribution="allegation", cause="geopolitics", source_name="Yerel basın",
                             source_class="secondary"),
        GOLD: said(GOLD, "gold", kind="observation", effect="none", cause=None, metric="price", change="up",
                          value_text="yüzde 2,1"),
        TARGET: said(TARGET, "crude oil", attribution="forecast", state="forecast", effect="none", cause="geopolitics",
                            metric="price", change="up", source_name="Örnek Bank", source_class="secondary",
                            value_text="95 dolara"),
        RATES: said(RATES, "gold", subjects=[{"type": "macro", "name": "rates", "role": "subject"}], effect="none",
                           cause="monetary", metric=None, change=None, source_name="Merkez Bankası", source_class="primary"),
    }, at(27, 20, 30), same={HALT_AGAIN: HALT, HALT_THIRD: HALT})
    job(db, "radar-sync", at(27, 20, 40))
    for symbol, before, last in (("BZ=F", 71.9, 76.4), ("GC=F", 2610.0, 2664.8), ("NG=F", 3.11, 3.38)):
        close(db, symbol, 25, before)
        close(db, symbol, 26, last)


# --- 3. a failed and incomplete day ----------------------------------------------------------------------------------------

def failed(db, monkeypatch):
    clocks = Clock(monkeypatch)
    switches(monkeypatch)
    tags(db)
    earlier_days(db, clocks, per_day=1)
    clocks.set(at(27, 7))
    scan(db, job(db, "eye", at(27, 7), "error"), "07:00", fail="not_a_sitemap")
    clocks.set(at(27, 13))
    scan(db, job(db, "eye", at(27, 13)), "13:00", results=("read", "read", "text_missing", "failed"))
    clocks.set(None)                                       # no pass at all for 20:00
    post(db, 1, "Bir bakır madeninde grev.", hour=13, title="Bakır madeninde grev kararı", tags=["Bakır"])
    post(db, 2, "Gümrük vergisi.", hour=13, title="Alüminyuma ek gümrük vergisi gündemde", tags=["Alüminyum"])
    post(db, 3, "", hour=13, title="Abonelere özel petrol notu", tags=["Petrol"], cut=True)
    db.execute("INSERT INTO eye_processing (article_id, stage, status, reason, created_at) SELECT id, 'summary', 'failed', "
               "'model_unavailable', ? FROM articles WHERE url LIKE '%ornek-2/'", (clock.utc_iso(at(27, 13)),))
    db.execute("INSERT INTO radar_ai_pauses (executor, resume_at, reason, created_at) VALUES ('codex', ?, 'quota', ?)",
               (clock.utc_iso(at(27, 23)), clock.utc_iso(at(27, 14))))
    db.commit()
    job(db, "radar-sync", at(26, 20, 40))
    job(db, "radar-sync", at(27, 13, 20), "error")
    delivery.record("2026-12-26", "telegram", "sending", at(26, 21))
    delivery.record("2026-12-26", "telegram", "failed", at(26, 21), reason="TimeoutError")


SCENARIOS = {"normal": normal, "geopolitical": geopolitical, "failed": failed}
