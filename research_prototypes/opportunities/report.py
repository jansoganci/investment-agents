"""The Turkish report. The core returns codes and numbers; only this file turns them into words. Nothing is added that the
data does not hold."""

from __future__ import annotations

from research_prototypes.opportunities import selection
from research_prototypes.opportunities.exposure import NEEDS

BANNER = ("> ⚠️ **SENTETİK SENARYO — DENEYSEL PROTOTİP.** Şirketler, rakamlar, fiyatlar ve olaylar uydurmadır; gerçek haber ya da "
          "gerçek piyasa verisi değildir. Bu bir al / sat önerisi değildir.")
BUCKET = {selection.RESEARCH: "Şimdi araştır", selection.WATCH: "İzle", selection.ARCHIVE: "Arşivle"}
DIRECTION = {"positive": "olumlu", "negative": "olumsuz", "mixed": "karışık"}
FAMILY = {"supply": "arz", "demand": "talep", "inventory": "stok"}
STATUS = {"confirmed": "doğrulanmış", "planned": "karar / plan (henüz olmadı)", "forecast": "tahmin", "allegation": "iddia",
          "unconfirmed": "doğrulanmamış", "capacity": "kapasite",
          "hypothesis": "çıkarım (söylenmedi)"}
SOURCE = {"primary": "birincil", "secondary": "ikincil", "none": "kaynak sayılmaz"}
ROLE = {"producer": "üretici", "competitor": "rakip üretici", "consumer": "tüketici (girdi alan)", "supplier": "tedarikçi (talepten yararlanan)",
        "substitute": "ikame ürün", "affected_producer": "olaydan doğrudan etkilenen üretici"}
RELATION = {"produces": "üretir", "consumes": "girdi olarak kullanır", "supplies": "tedarik eder", "substitutes": "yerine geçer",
            "competes": "rakip satıcı",
            "drives_demand": "talebini artırır", "member": "şirketi"}
QUESTION = {"changed": "Ne değişti?", "material": "Ekonomik olarak önemli mi?", "duration": "Geçici mi, yapısal mı?",
            "expectation": "Önceden ne bekleniyordu?", "priced_in": "Ne kadarı fiyatlanmış olabilir?",
            "testable": "Tez sınanabilir mi?"}
ANSWER = {"yes": "Evet", "announced": "Açıklandı", "forecast_only": "Yalnız tahmin", "no": "Hayır", "unknown": "Bilinmiyor",
          "structural": "Yapısal", "temporary": "Geçici", "expected": "Bekleniyordu", "not_expected": "Beklenmiyordu",
          "large_move": "Büyük hareket oldu", "some_move": "Kısmi hareket", "little_move": "Az hareket"}
NOVELTY = {"new": "yeni", "updated": "yeni bilgi geldi", "repeat": "yeni bilgi yok"}
METRIC_NEEDED = {"revenue_share": "gelir payı", "production_volume": "üretim miktarı", "ebit_margin": "faaliyet marjı",
                 "unit_cost": "birim maliyet", "hedged_share": "korunma (hedge) oranı", "capex_need": "yatırım harcaması ihtiyacı",
                 "input_cost_share": "girdinin maliyetteki payı", "cogs_to_revenue": "satış maliyeti / gelir",
                 "pass_through": "maliyeti müşteriye yansıtma oranı", "inventory_months": "stok (ay)",
                 "segment_revenue_share": "ilgili segmentin gelir payı", "order_backlog": "sipariş defteri",
                 "capacity_utilisation": "kapasite kullanımı"}
CAVEAT = {"scenario": "senaryo, tahmin değil", "volumes_and_costs_held": "miktar ve maliyet sabit",
          "volumes_held": "miktar sabit", "before_hedging": "KORUNMA ÖNCESİ (oran bilinmiyor)",
          "before_pass_through": "FİYAT YANSITMA ÖNCESİ (fiyat gücü bilinmiyor)"}
ESTIMATE = {"revenue_change": "gelir", "ebit_margin_change_pp": "faaliyet marjı", "gross_margin_change_pp": "brüt marj"}
REFUSAL = {"mixed_direction": "bu şirket için yön karışık", "revenue_exposure_unknown": "gelir payı bilinmiyor",
           "input_share_or_cost_base_unknown": "girdi payı ya da maliyet tabanı bilinmiyor",
           "scope_or_period_mismatch": "rakamlar farklı kapsam ya da dönemden (segment / konsolide, yıl)",
           "no_price_arithmetic": "bu rolde sonuç fiyata değil miktar ve siparişe bağlı"}
WHY_UNKNOWN = {"no_affected_volume": "etkilenen miktar için kaynaklı rakam yok",
               "no_market_volume": "pazar büyüklüğü için kaynaklı rakam yok", "units_differ": "iki rakamın birimi farklı",
               "no_source_for_duration": "süreyi söyleyen kaynak yok",
               "no_earlier_expectation": "önceki beklenti kayıtlı değil; sürpriz denemez",
               "no_price_history": "olay çevresinde fiyat verisi yok",
               "stale_or_missing_price": "fiyat verisi eksik ya da eski"}
CONDITION = {"triggered": "❌ gerçekleşti (tez düştü)", "holding": "henüz gerçekleşmedi", "no_data": "veri yok",
             "expired": "süresi doldu, gerçekleşmedi"}
VERDICT = {"broken": "Tez düştü", "weakened": "Tez zayıfladı", "untested": "Sınanamıyor (temel veri yok)",
           "standing": "Şimdilik ayakta"}
ALTERNATIVE_STATE = {"plausible": "**olası açıklama**", "not_enough": "tek başına yetmiyor", "unchecked": "kontrol edilmedi"}
ALTERNATIVE = {
    "broad_market": "Olay değil, genel emtia / piyasa yükselişi (dolar, faiz)",
    "supply_response": "Diğer üreticiler, hurda veya stoklar açığı kapatır",
    "demand_weakness": "Talep de düşüyor ve kayıp arzı dengeliyor",
    "double_ordering": "Müşteriler aynı ihtiyacı iki kez sipariş ediyor; siparişler sonra iptal olur",
    "capacity_wave": "Yeni kapasite gelir ve fiyat gücünü alır",
    "capex_cut": "Alıcılar yatırım planlarını kısar",
    "relocation": "Stok yalnız yer değiştirdi"}
NEEDED_DATA = {"basket": "emtia ve sepet fiyatı", "production_and_inventories": "üretim ve borsa stok verisi",
               "orders_and_consumption": "sipariş ve tüketim verisi", "cancellations": "iptaller, sipariş / fatura oranı",
               "announced_capacity": "açıklanan kapasite ve tarihleri", "buyer_guidance": "alıcıların sonraki yatırım planı",
               "total_stocks": "borsa içi ve dışı toplam stok"}
VEHICLE = {"us_equity": "ABD hissesi", "non_us_equity": "ABD dışı hisse", "etf_equity": "hisse ETF'i",
           "etf_physical": "fiziki emtia ETF'i", "etf_futures": "vadeli işlem ETF'i", "future": "vadeli kontrat",
           "spot": "spot referans"}
EXPOSURE_KIND = {"equity": "Dolaylı: şirket riski ve kaldıraç", "equity_basket": "Dolaylı: hisse sepeti",
                 "direct": "Doğrudan emtia (ücret düşülür)", "futures": "Vadeli fiyat: spottan sapabilir (roll maliyeti)",
                 "reference_only": "Yatırılamaz, yalnız referans"}
TO_RESEARCH = {"us_equity": "filing, maruziyet rakamları, değerleme", "non_us_equity": "yerel dil raporları, muhasebe, kur, erişim",
               "etf_equity": "içerik, ağırlık, yoğunlaşma, ücret, likidite", "etf_physical": "saklama, ücret, prim, likidite",
               "etf_futures": "roll maliyeti, ücret, vade ayları, likidite", "future": "vade eğrisi; sistemin kapsamı dışında",
               "spot": "hangi kalite ve teslim yeri"}
UNSUPPORTED = {"no_sec_annual_report": "SEC yıllık raporu yok", "not_us_listed": "ABD'de kote değil, SEC filing yok",
               "not_a_company": "şirket değil"}
OUT_OF_SCOPE = {"bank": "banka", "insurance": "sigorta", "reit": "gayrimenkul yatırım ortaklığı", "utility": "kamu hizmeti"}


def _share(value: float) -> str:
    return f"%{value * 100:.1f}"


def _pct(value: float) -> str:
    return f"{value * 100:+.1f}%"


def reason_text(reason: dict) -> str:
    code = reason["code"]
    if code == "passed":
        return "Tüm kapıları geçti" + ("; karşı inceleme zayıflattı (6. bölüm)" if reason["weakened"] else "")
    if code == "no_change":
        said = ", ".join(STATUS[s] for s in reason["statuses"]) or "yok"
        return f"Olan ya da karara bağlanan bir şey yok (elde yalnız: {said})"
    if code == "not_material":
        return f"Ekonomik olarak önemsiz ({_share(reason['share'])})"
    if code == "large_price_move":
        return (f"Fiyat şimdiden çok hareket etti ({reason['symbol']} {_pct(reason['move'])}, ölçüt "
                f"{_pct(reason['benchmark'])})")
    if code == "materiality_unknown":
        return f"Önemi bilinmiyor ({WHY_UNKNOWN[reason['why']]})"
    if code == "stale":
        return f"{reason['days']} gündür yeni bilgi yok"
    if code == "over_cap":
        return f"Tüm kapıları geçti ama haftalık {reason['cap']} sınırında sıraya giremedi"
    if code == "already_researched":
        return f"{reason['on']} tarihinde araştırıldı; o günden beri yeni bir olay ya da karar yok"
    return {"invalidated": "Bir geçersizlik koşulu gerçekleşti", "forecast_only": "Yalnız tahmin var; henüz bir şey olmadı",
            "announced_only": "Açıklandı, henüz olmadı", "not_testable": "Tez henüz sınanamıyor",
            "no_company": "İzin verilen halkalarda şirket yok", "no_documented_path": "Hiçbir şirkete belgeli bir yol yok"}[code]


def answer_note(a: dict, key: str) -> str:
    answer = a["answers"][key]
    data = answer.data
    dates = {e["id"]: e["published_at"] for e in a["evidence"]}
    when = ", ".join(sorted({dates[i] for i in answer.evidence if i in dates}))
    if key == "changed":
        note = {"fact_happened": "gerçekleşmiş olgu", "decided_by_primary_source": "birincil kaynak karar verdi, henüz olmadı",
                "only_expectation": "yalnız beklenti", "nothing_happened_or_decided": "gerçekleşen ya da karara bağlanan bir şey yok"}[
            answer.code]
    elif answer.code == "stale_or_missing_price":
        names = ["olayın kendi varlığı (işlem gören fiyatı yok)" if s == "asset" else s for s in data["missing"]]
        note = f"{WHY_UNKNOWN[answer.code]}: {', '.join(names) or 'izlenecek seri yok'}. Hareket yok demek değildir"
    elif answer.value == "unknown":
        note = WHY_UNKNOWN[answer.code]
    elif key == "material":
        note = (f"{data['affected']:g} / {data['market']:g} {data['unit']} = {_share(data['share'])} "
                f"(önerilen sınır {_share(data['limit'])})")
    elif key == "duration":
        note = f"{data['months']:g} ay" + ("" if data["status"] == "confirmed" else f" — {STATUS[data['status']]}, olgu değil")
    elif key == "expectation":
        note = data["claim"]
    elif key == "priced_in":
        note = (f"{data['symbol']} {_pct(data['move'])}, ölçüt {_pct(data['benchmark'])} (ilk haber {data['since']}; "
                f"{data['series']} seriden en büyük fark). Fiyat hareketi, bilginin fiyatlandığının kanıtı değildir")
        if data["missing"]:
            note += f". {len(data['missing'])} seride fiyat eksik ya da eski"
    else:
        note = (f"ölçüsü, sınırı ve tarihi olan {data['count']} koşul" if answer.value == "yes"
                else "tezi yanlışlayacak koşul yazılmamış")
    return note + (f" ({when})" if when else "")


def _table(head: list, rows: list) -> list:
    def cell(value):
        return str(value).replace("|", "\\|")
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(cell(v) for v in row) + " |" for row in rows)]


def _name(view, key: str) -> str:
    return view.companies[key]["name"] if key in view.companies else view.nodes[key]["label"]


def _value(fact: dict) -> str:
    return f"%{fact['value'] * 100:g}" if fact["unit"] == "share" else f"{fact['value']:g} {fact['unit']}"


def _unsupported(reason: str) -> str:
    head, _, tail = reason.partition(":")
    return f"iş modeli kapsam dışı ({OUT_OF_SCOPE.get(tail, tail)})" if head == "out_of_scope" else UNSUPPORTED[head]


def _measured(x: dict) -> str:
    m = x.get("measured")
    if not m:
        return NEEDED_DATA[x["needs"]]
    return f"emtia {_pct(m['move'])}, sepet {_pct(m['basket'])} ({m['since']} öncesinden beri)"


def _missing(metrics: list) -> str:
    return ", ".join(METRIC_NEEDED[m] for m in metrics)


def _verdict(a: dict) -> str:
    unchecked = sum(x["state"] == "unchecked" for x in a["challenge"]["alternatives"])
    text = VERDICT[a["challenge"]["verdict"]]
    return f"{text} · {unchecked} alternatif sınanmadı" if unchecked else text


def _what_we_know(a: dict) -> list:
    rows = [[e["published_at"], e["source"], SOURCE[e["source_class"]],
             ("beklenti (olay öncesi)" if e.get("role") == "baseline" else STATUS[e["status"]])
             + (" · **karşı kanıt**" if e.get("contradicts") else ""), e["claim"]] for e in a["evidence"]]
    return ["## 1. Ne biliyoruz?", "", *_table(["Tarih", "Kaynak", "Tür", "Durum", "İfade"], rows)]


def _significance(a: dict) -> list:
    rows = [[QUESTION[k], ANSWER[a["answers"][k].value], answer_note(a, k)] for k in QUESTION]
    return ["## 2. Olay önemli ve yeni mi?", "", *_table(["Soru", "Cevap", "Dayanak"], rows)]


def _transmission(view, a: dict, rules: dict) -> list:
    out = ["## 3. Aktarım zinciri", ""]
    if a["pressures"]:
        root = view.nodes[a["development"]["asset"]]["label"]
        out += [f"**Baskı ({root}):** " + " · ".join(f"{FAMILY[f]} tarafı {DIRECTION[d]}" for f, d in a["pressures"].items())
                + ". Arz, talep ve stok baskıları ayrı tutulur; tek bir yön skoruna toplanmaz.", ""]
    rows = []
    for t in a["targets"]:
        best = sorted(t.paths, key=lambda p: (p.links, not p.documented, p.nodes))[0]
        chain = _name(view, best.nodes[0])
        for relation, node in zip(best.relations, best.nodes[1:]):
            chain += f" —[{RELATION[relation]}]→ {_name(view, node)}"
        rows.append([view.companies[t.company]["name"], ROLE[t.role],
                     ", ".join(f"{FAMILY[f]}: {DIRECTION[d]}" for f, d in t.directions.items()), best.links,
                     "belgeli" if best.documented else "**varsayım**", chain])
    out += _table(["Şirket", "Rol", "Yön", "Halka", "Güven", "Yol"], rows) if rows else ["Bu olaydan bir şirkete izinli yol yok."]
    return out + ["", f"En çok {rules['max_links']} halka; {rules['max_links_documented']}. halka yalnız yolun tamamı belgeliyse. "
                  f"Sınır yüzünden kesilen yol sayısı: {a['cut']}. Yön, araştırılacak yöndür; büyüklük değildir."]


def _exposure(view, a: dict, rules: dict) -> list:
    out = ["## 4. Finansal maruziyet", "",
           f"Hesap yalnız gerekli rakamların hepsi kaynaklıysa yapılır. Senaryo: olayın yönünde %{rules['sensitivity_shock'] * 100:g} "
           "fiyat hareketi."]
    for e in a["exposures"]:
        out += ["", f"### {view.companies[e.company]['name']} — {ROLE[e.role]}", ""]
        if e.known:
            rows = [[METRIC_NEEDED[m], _value(e.known[m]), e.known[m]["period"],
                     "konsolide" if e.known[m]["scope"] == "consolidated" else e.known[m]["scope"], e.known[m]["source"]]
                    for m in NEEDS[e.role].values() if m in e.known]
            out += [*_table(["Ölçü", "Değer", "Dönem", "Kapsam", "Kaynak"], rows), ""]
        if e.missing:
            out.append(f"- **Bilinmiyor:** {_missing([m for _, m in e.missing])}.")
        for est in e.estimates:
            value = _pct(est["value"]) if est["unit"] == "share" else f"{est['value']:+.2f} puan"
            out.append(f"- **Duyarlılık:** emtia fiyatı {est['shock'] * 100:+g}% olursa {ESTIMATE[est['metric']]} {value} "
                       f"({'; '.join(CAVEAT[c] for c in est['caveats'])}).")
            if est.get("lag_months"):
                out.append(f"- **Gecikme:** eldeki stok yaklaşık {est['lag_months']:g} ay; etki bundan sonra görünür.")
        out += [f"- **Hesap yok:** {REFUSAL[why]}." for why in e.refused]
    if not a["exposures"]:
        out += ["", "Şirket yok; maruziyet hesaplanmadı."]
    return out


def _vehicles(a: dict) -> list:
    rows = [[f"{v['name']} (`{v['id']}`)", VEHICLE[v["type"]], EXPOSURE_KIND[v["exposure"]],
             "✅ destekliyor" if v["agent3"] else f"⛔ desteklemiyor: {_unsupported(v['agent3_reason'])}",
             TO_RESEARCH[v["type"]]] for v in a["vehicles"]]
    head = ["Araç", "Tür", "Maruziyet türü", "Agent 3", "Ayrıca araştırılmalı"]
    return ["## 5. Yatırım araçları", "", *(_table(head, rows) if rows else ["Kayıtlı araç yok."])]


def _challenge(a: dict) -> list:
    ch = a["challenge"]
    out = ["## 6. Tezi çürütme", "", "### Başka açıklamalar", ""]
    out += _table(["Alternatif", "Durum", "Ayırt edecek veri / ölçüm"],
                  [[ALTERNATIVE[x["key"]], ALTERNATIVE_STATE[x["state"]], _measured(x)] for x in ch["alternatives"]]) \
        if ch["alternatives"] else ["Baskı yönü olmadığı için alternatif üretilmedi."]
    out += ["", "### Karşı kanıt", ""]
    out += [f"- {e['published_at']} · {e['claim']} ({STATUS[e['status']]})" for e in ch["against"]] or \
           ["- Kayıtlı karşı kanıt yok. Bu, karşı kanıt olmadığı anlamına gelmez."]
    out += ["", "### Eksik kanıt", ""]
    unknown = [QUESTION[g["question"]] for g in ch["missing"] if "question" in g]
    short = sum("company" in g for g in ch["missing"])
    out += [f"- Cevabı bilinmeyen sorular: {', '.join(unknown) if unknown else 'yok'}",
            f"- Maruziyet rakamı eksik şirket: {short} / {len(a['targets'])}"]
    out += ["", "### Geçersizlik koşulları", ""]
    out += _table(["Koşul", "Son tarih", "Durum"],
                  [[c["text"], c["by"], CONDITION[c["state"]]] for c in ch["invalidation"]]) if ch["invalidation"] else ["Yok."]
    return out


def _next_steps(view, a: dict) -> list:
    todo = [f"{view.companies[e.company]['name']}: {_missing([m for _, m in e.missing])} bul." for e in a["exposures"] if e.missing]
    todo += [f"Alternatifi sına ({ALTERNATIVE[x['key']]}): {NEEDED_DATA[x['needs']]}." for x in a["challenge"]["alternatives"]
             if x["state"] != "not_enough"]
    todo += [f"{view.companies[t.company]['name']} bağlantısını belgele; şu an varsayım." for t in a["targets"] if not t.documented]
    return ["## 7. Sıradaki araştırma işleri", "", *([f"{i}. {text}" for i, text in enumerate(todo, 1)] or ["Açık iş yok."])]


def development_report(week: dict, development_id: str) -> str:
    view, rules = week["view"], week["rules"]
    a = next(x for items in week["buckets"].values() for x in items if x["id"] == development_id)
    dev, ch = a["development"], a["challenge"]
    out = [f"# {dev['title']}", "", BANNER, "",
           f"**Veri kesim günü:** {week['as_of']} · **Karar:** {BUCKET[a['bucket']]} · **Yenilik:** {NOVELTY[a['novelty']]} · "
           f"**Karşı inceleme:** {_verdict(a)} · "
           f"**Sonraki gözden geçirme:** {ch['review_on']}", "",
           f"**Neden bu karar:** {'; '.join(reason_text(r) for r in a['reasons'])}.", "",
           f"**Tez (sentetik senaryoda elle yazıldı):** {dev['thesis']}", ""]
    for section in (_what_we_know(a), _significance(a), _transmission(view, a, rules), _exposure(view, a, rules),
                    _vehicles(a), _challenge(a), _next_steps(view, a)):
        out += [*section, ""]
    out += ["---", f"_Kurallar: `{rules['version']}` (öneri, onaylanmadı). Model çağrısı, gerçek veri ve portföy bilgisi yok._"]
    return "\n".join(out) + "\n"


def week_report(week: dict) -> str:
    buckets = week["buckets"]
    out = [f"# Haftalık araştırma adayları — {week['as_of']}", "", BANNER, "",
           " · ".join(f"**{BUCKET[b]}:** {len(buckets[b])}" for b in BUCKET)
           + f". En çok {week['rules']['max_research_now']} olay seçilir; kota yoktur, sıfır da olabilir.", ""]
    for bucket, title in BUCKET.items():
        rows = []
        for a in buckets[bucket]:
            rows.append([a["development"]["title"], ANSWER[a["answers"]["changed"].value],
                         _share(a["share"]) if a["share"] is not None else "?",
                         ANSWER[a["answers"]["duration"].value], ANSWER[a["answers"]["priced_in"].value],
                         _verdict(a), f"{sum(v['agent3'] for v in a['vehicles'])} / {len(a['vehicles'])}",
                         "; ".join(reason_text(r) for r in a["reasons"])])
        head = ["Olay", "Değişti mi", "Pay", "Süre", "Fiyat", "Karşı inceleme", "Agent 3", "Neden"]
        out += [f"## {title}", "", *(_table(head, rows) if rows else ["Bu hafta yok."]), ""]
    if week["review_due"]:
        out += ["## Gözden geçirme günü gelenler", "", *(f"- `{d}`" for d in week["review_due"]), ""]
    out.append("_“Agent 3” sütunu: kayıtlı araçların kaçını bugünkü Agent 3 analiz edebilir._")
    return "\n".join(out) + "\n"
