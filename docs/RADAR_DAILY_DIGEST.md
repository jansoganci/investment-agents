# Daily Radar digest (Telegram)

One Turkish message a day: did the system work, what the news was about, which developments are worth a look, which signals
are which, and what is not known. Built from stored data only. **No model, no network, no database write.** Built and tested on
made-up data; not scheduled, nothing has been sent.

```text
articles · tags · eye_* · runs · radar_claims/events · prices  (read only, column allow-list)
  -> collection.py   did it work
  -> topics.py       articles and events per entity, change of attention
  -> developments.py top developments, signals, unanalysed headlines
  -> render.py       one plain-text Turkish message
  -> delivery.py     once a day; retry; ledger file beside the database
  -> stdout          the scheduler delivers it, as with every job
```

```bash
uv run python -m shared.radar.digest preview
```

```bash
uv run python -m shared.radar.digest run
```

`preview [--date YYYY-MM-DD]` records nothing. `run` prints the message once per day; with nothing to send it prints nothing.
`status --date D` and `mark --date D --delivered|--failed` read and correct the delivery ledger.

## Rules

**Window.** A digest day runs from the delivery time of the day before to the delivery time of the day (default 21:00
Istanbul), so no article falls between two digests.

**Did it work.** Expected = enabled sources × scan slots already due. The slot rule is the Eye report's own (`coverage`): only
a pass labelled for that slot confirms it; an unlabelled pass makes it *unknown*; no possible pass makes it *no record*.

| Headline | When |
|---|---|
| ✅ çalıştı | every due slot confirmed, no known problem |
| ⚠️ kısmen | a failed, partial, missing or cut-off scan, a failed processing step or job, or a stale sync |
| ❔ doğrulanamıyor | scans ran, but not all slots can be confirmed |
| ❌ çalışmadı | no scan read anything and no new article, though scans are tracked |
| ❔ bilinmiyor | nothing was ever recorded |

Also shown when true: cut, old (published over 72 h before) and undated posts, analysis coverage, AI quota pause, failed
summaries, failed jobs, sync off or older than 14 h, no new article for 24 h, yesterday's digest not delivered.

**Topics.** Articles come from confirmed tags and companies (the Radar view's mapping). Events are counted apart, from the
stored analysis: `olay ?` = none of the articles was analysed, `2+ olay` = some were not. A commodity or company counts the
events whose claims support it; a sector or region counts the events of its articles. Change is against the average of the
covered days among the last 7 (at least 3): ▲ from 3 articles and twice the average, ▼ from an average of 3 down to a third,
and ▼ only when today's scans are complete.

**Developments.** One per stored event with something new. Not ordered by article count:

| Adds | Points |
|---|---|
| confirmed or attributed supply, demand or inventory effect on a commodity | 3 (another effect: 2) |
| cause: disruption, rules or trade, quota, geopolitics, monetary | 2 |
| happened and stated as fact | 2 (planned or proposed: 1) |
| primary source | 2 (secondary: 1) |
| a number; its own reports point both ways | 1 each |
| repetition | at most 2 |
| every claim flagged by the code checks | −2 |

A concluded claim (`reading = inferred`) adds nothing. Under 3 points an event is left out; the list is never padded. At most 2 per commodity. An event that only says the opposite
of a listed one is shown under it ("Çelişen"), not as its own item. Confidence is at most *orta*: one publisher confirms
nothing. "Nasıl" is a fixed sentence per effect or cause (a general rule, not a measurement). "Bak" is a fixed question.

**Signals, never mixed:** market closes from the price table (dated; marked `ESKİ` after 4 days) · price moves a post reports ·
price pressure from confirmed supply, demand and inventory drivers, **each in its own column** · forecasts · allegations ·
hypotheses (from one column that points one way only).

**Without analysis** (off, paused, failed) there are no developments. Unanalysed posts are offered as headlines picked by
words and labelled as such. The collection summary and article counts still work.

**Safety.** Plain text. Titles, quotes and names are one line, cannot form a command, mention or link, and are replaced when
they hold trading advice or a price target. Source addresses carry no query. Article text and portfolio tables cannot be read.

**Length.** One message, at most 4096 UTF-16 units, never split. Too long: quotes go, then signal lines, then detail, then
developments beyond three; at the end whole lines. An address is never cut.

## Delivery

```text
run -> due day? -> lock -> already sent? stop
    -> stored text, or build and store it -> "sending" -> print -> "sent" | "failed"
```

| Case | Result |
|---|---|
| run again the same day | nothing |
| print failed, or `mark --failed` | the next run sends the **stored** text again |
| 3 attempts used | gives up; the next digest says yesterday's was not delivered |
| more than 15 h after the delivery time | not sent any more |
| run died between `sending` and `sent` | retried after 10 minutes; a duplicate is possible here, chosen over a lost digest |
| the digest cannot be built | one `ERROR · radar-digest` message a day |

The ledger is `radar-digest.jsonl` beside the database: append-only, not in the nightly backup. Losing it can repeat one
digest, nothing more.

**Limit:** "sent" means handed to the scheduler. If Telegram delivery fails after that, only `mark --failed` can know it.

## Settings (optional)

No `settings.yaml` change is needed to run; these are the defaults:

```yaml
radar:
  digest:
    delivery_time: "21:00"      # Istanbul
    retry_hours: 15
    max_attempts: 3
    max_length: 4096
    top: 5
    page_url: https://karar.truecost.lol/agents/
    # prices: {Brent: "BZ=F", Altın: "GC=F", Bakır: "HG=F", Doğal gaz: "NG=F", DXY: "DX-Y.NYB"}
```

## Integration changes (not made here)

Each needs the owner's approval.

1. **Hermes job** (and a row in `SCHEDULE.md`): `run` at 21:00, again at 21:20 and 21:50 as retries. Deliver stdout **as is**:
   no model rewriting, **no Telegram parse mode**, link previews off. Empty output = no message.
2. **Delivery answer:** if Hermes can see a failed send, call `mark --date D --failed`.
3. **`settings.yaml`:** add the block above if the defaults should be visible; `hours` gets a `digest` line. Changing
   `delivery_time` also needs the Hermes job changed.
4. **`runs` row:** the job writes none, to stay read-only on the database. If `/status` should show it, wrap `run` in
   `runlog.run("radar-digest")`; that opens a write connection, which applies pending database upgrades.
5. **Eye schedule flags:** until Hermes passes `--scheduled --slot`, every day reads "planlı saatler doğrulanamıyor". This is
   the single change that makes the first section useful.
6. **Project records:** `STATUS.md`, `DECISIONS.md` (21:00, plain text, ranking), `GLOSSARY.md` (`radar.digest`,
   `radar-digest.jsonl`).
7. **Prices:** closes appear only for symbols the price job already stores; copper and gas are stored only when a stock with a
   card is linked to them.

**`extract.v3` ([PR #84](https://github.com/jansoganci/investment-agents/pull/84), merged):** this branch sits on top of it and
the tests pass there. An unlisted or unverified name is not counted, and a concluded claim (`reading = inferred`) is neither
scored, listed as a price move nor counted as pressure. The digest does not yet show `cause_quote`, quote concluded claims as
hypotheses, or name the unlisted names that wait for a decision.

## Not done, not verified

- No real data, so ranking quality, message length on a heavy day and word-picked headlines are untested on real posts.
- Not seen on a phone: no message was sent.
- "Neden" and "Bak" are templates. They point at what to check, they do not interpret.
- Contradictions are found only between analysed supply, demand and inventory claims, not between numbers or wording.
- Decision Desk has no page for developments yet, and its daily tabs need the sync and the D1 binding; the links open the
  Radar and health pages only.

## Examples (made-up data)

No post, company or event below is real. A test keeps these equal to what the program writes
(`uv run python -m tests.radar.digest.render_examples`).

### 1. Normal market day

<!-- example: normal -->
```text
📰 GÜNLÜK HABER ÖZETİ · 27.12.2026
26.12 21:00 → 27.12 21:00 (TSİ)

✅ Sistem çalıştı
Planlı tarama: 3 beklenen → 3 tamam
Yeni yazı: 9 · 1 kesik
Analiz: 8/8

📊 GÜNDEM
• Bakır 4 yazı · 2 olay ▲ (ort. 1,0)
• Nikel 2 yazı · 1+ olay
• Alüminyum 1 yazı · 1 olay
• Petrol 1 yazı · 1 olay
Şirket: Kurgu Madencilik 2 yazı · 1 olay
Sektör: Enerji 1 yazı · 1 olay
Bölge: Çin 1 yazı · 1 olay

🔎 İNCELENMEYE DEĞER 5 GELİŞME
(“Nasıl” genel kuraldır, ölçüm değil. “Çelişen” yoksa analiz
edilen yazılarda karşı bilgi bulunmadı.)

1) Kurgu Madencilik bakır üretimini durdurdu
“Kurgu Madencilik, Örnek sahasında bakır üretimini grev nedeniyle 10 gün durdurdu.”
Aktaran: Kurgu Madencilik (birincil)
Neden: Bakır fiyatı → üretici ve kullanıcı marjı; Kurgu Madencilik faaliyeti
Nasıl: arz azalır → diğer koşullar aynıysa fiyatta yukarı baskı
Güven: orta — tek yayıncı
Bak: Ne kadar sürecek, toplam arzın kaçta kaçı etkileniyor?
↳ #8 Emtia Defteri: https://www.emtiadefteri.com/ornek-1/ (+1 yazı)

2) Endonezya nikel kotasını kısmayı planlıyor
“Endonezya hükümetinin 2027 için nikel üretim kotasını yüzde 15 azaltmayı planladığı bildirildi.”
Aktaran: Endonezya hükümeti (birincil)
Neden: Nikel fiyatı → üretici ve kullanıcı marjı
Nasıl: arz azalır → diğer koşullar aynıysa fiyatta yukarı baskı
Güven: orta — planlanan, henüz olmadı, tek yayıncı
Bak: Karar ne zaman kesinleşir, kapsamı ne?
↳ #10 Emtia Defteri: https://www.emtiadefteri.com/ornek-3/

3) Çin bakır ithalatı arttı
“Çin'in bakır ithalatı kasım ayında yüzde 8 arttı.”
Neden: Bakır fiyatı → üretici ve kullanıcı marjı
Nasıl: talep artar → diğer koşullar aynıysa fiyatta yukarı baskı
Güven: düşük — tek yayıncı, kimin söylediği yazmıyor
Bak: Aynı eğilim başka veride de görülüyor mu, geçici mi?
↳ #14 Emtia Defteri: https://www.emtiadefteri.com/ornek-7/

4) Alüminyum stoklarında gerileme
“Londra depolarındaki alüminyum stokları bu hafta yüzde 4 geriledi.”
Neden: Alüminyum fiyatı → üretici ve kullanıcı marjı
Nasıl: stok azalır → tampon daralır, fiyatta yukarı baskı
Güven: düşük — tek yayıncı, kimin söylediği yazmıyor
Bak: Aynı eğilim başka veride de görülüyor mu, geçici mi?
↳ #11 Emtia Defteri: https://www.emtiadefteri.com/ornek-4/

5) Petrol talebi için zayıflama beklentisi
“Örnek Bank, gelecek yıl küresel petrol talebinin zayıflayacağını tahmin ediyor.”
Aktaran: Örnek Bank
Neden: Petrol fiyatı → üretici ve kullanıcı marjı
Nasıl: talep azalır → diğer koşullar aynıysa fiyatta aşağı baskı
Güven: düşük — tahmin, tek yayıncı
Bak: Tahmin hangi varsayıma dayanıyor, tutmazsa ne olur?
↳ #13 Emtia Defteri: https://www.emtiadefteri.com/ornek-6/

📈 SİNYALLER
Gözlenen kapanış:
• Brent 71,90 (+%1,3) · 26.12
• Bakır 4,47 (−%1,1) · 26.12
• DXY 104,00 (−%0,1) · 26.12
Yazıda bildirilen fiyat hareketi:
• Bakır ↓ yüzde 1,2 (#12)
Fiyata baskı: arz · talep · stok (kural; birbirine eklenmez):
• Bakır: arzdan ↑ (1 olay), talepten ↑ (1 olay)
• Alüminyum: stoktan ↑ (1 olay)
Tahmin:
• Örnek Bank: yukarıdaki 5. gelişme
Varsayım (test edilmedi):
• Baskı ↑ (Bakır, Alüminyum): üretenler lehine, kullananlar aleyhine olabilir

❓ BELİRSİZ
• 1 yazı analiz edilmedi.
• Tüm yazılar tek yayıncıdan; bağımsız doğrulama yok.
• Fiyat etkisi ölçülmedi; baskı yönü genel kuraldır.

🔗 Radar: https://karar.truecost.lol/agents/
🩺 Sistem: https://karar.truecost.lol/agents/#/saglik
Al/sat önerisi değildir.
```

### 2. Major geopolitical event day

<!-- example: geopolitical -->
```text
📰 GÜNLÜK HABER ÖZETİ · 27.12.2026
26.12 21:00 → 27.12 21:00 (TSİ)

✅ Sistem çalıştı
Planlı tarama: 3 beklenen → 3 tamam
Yeni yazı: 10
Analiz: 10/10

📊 GÜNDEM
• Petrol 6 yazı · 4 olay ▲yeni
• Buğday 1 yazı · 1 olay
• Doğal gaz 1 yazı · 1 olay
• Altın 1 yazı · 0 olay
Sektör: Enerji 2 yazı · 2 olay
Makro: Faiz 1 yazı · 1 olay

🔎 İNCELENMEYE DEĞER 5 GELİŞME
(“Nasıl” genel kuraldır, ölçüm değil. “Çelişen” yoksa analiz
edilen yazılarda karşı bilgi bulunmadı.)

1) Kurgu Boğazı'nda tanker geçişleri durdu
“Kurgu Boğazı'nda petrol tankeri geçişleri askeri gerilim nedeniyle tamamen durdu.”
Aktaran: Kıyı Güvenliği (birincil)
Neden: Petrol fiyatı → üretici ve kullanıcı marjı
Nasıl: arz azalır → diğer koşullar aynıysa fiyatta yukarı baskı
Güven: orta — tek yayıncı
Bak: Fiziksel akış gerçekten kesildi mi, alternatif yol var mı?
↳ #8 Emtia Defteri: https://www.emtiadefteri.com/ornek-1/ (+2 yazı)
Çelişen: ters yönde haber: Kuzey kanalından yükleme yeniden başladı
↳ #12 Emtia Defteri: https://www.emtiadefteri.com/ornek-5/

2) Ham petrole yeni yaptırım önerisi
“Bloğun, ham petrol ihracatına yeni yaptırım ve fiyat tavanı önerdiği açıklandı.”
Aktaran: Blok sözcüsü (birincil)
Neden: Petrol fiyatı → üretici ve kullanıcı marjı
Nasıl: arz azalır → diğer koşullar aynıysa fiyatta yukarı baskı
Güven: orta — planlanan, henüz olmadı, tek yayıncı
Bak: Karar ne zaman kesinleşir, kapsamı ne?
↳ #13 Emtia Defteri: https://www.emtiadefteri.com/ornek-6/

3) Gaz sevkiyatı da askıda
“Kurgu Boğazı üzerinden yapılan doğal gaz sevkiyatı da askıya alındı.”
Neden: Doğal gaz fiyatı → üretici ve kullanıcı marjı
Nasıl: arz azalır → diğer koşullar aynıysa fiyatta yukarı baskı
Güven: düşük — tek yayıncı, kimin söylediği yazmıyor
Bak: Fiziksel akış gerçekten kesildi mi, alternatif yol var mı?
↳ #11 Emtia Defteri: https://www.emtiadefteri.com/ornek-4/

4) Merkez Bankası faizi sabit tuttu
“Merkez Bankası, gerilim nedeniyle politika faizini sabit tuttuğunu açıkladı.”
Aktaran: Merkez Bankası (birincil)
Neden: faiz ve dolar koşulları; emtia talebi ve şirket finansmanı
Nasıl: faiz/para politikası → dolar ve emtia talebi kanalı (yönü metinde yok)
Güven: orta — tek yayıncı
Bak: Piyasa bunu zaten fiyatlamış mı?
↳ #17 Emtia Defteri: https://www.emtiadefteri.com/ornek-10/

5) Buğday limanı için saldırı iddiası
“Yerel basın, bir buğday yükleme limanının saldırıda kapandığını ve sevkiyatın azaldığını iddia etti.”
Aktaran: Yerel basın
Neden: Buğday fiyatı → üretici ve kullanıcı marjı
Nasıl: arz azalır → diğer koşullar aynıysa fiyatta yukarı baskı
Güven: düşük — iddia, doğrulanmadı, tek yayıncı
Bak: Resmî teyit var mı?
↳ #14 Emtia Defteri: https://www.emtiadefteri.com/ornek-7/

+1 gelişme daha eşiği geçti (burada yok).

📈 SİNYALLER
Gözlenen kapanış:
• Brent 76,40 (+%6,3) · 26.12
• Altın 2.664,80 (+%2,1) · 26.12
• Doğal gaz 3,38 (+%8,7) · 26.12
Yazıda bildirilen fiyat hareketi:
• Altın ↑ yüzde 2,1 (#15)
Fiyata baskı: arz · talep · stok (kural; birbirine eklenmez):
• Petrol: arzdan çelişkili ↑↓ (2 olay)
• Doğal gaz: arzdan ↑ (1 olay)
Tahmin:
• Örnek Bank: “Örnek Bank, boğaz kapalı kalırsa petrolün 95 dolara çıkabileceğini tahmin ediyor.” (#16)
İddia (doğrulanmadı):
• Yerel basın: yukarıdaki 5. gelişme
Varsayım (test edilmedi):
• Baskı ↑ (Doğal gaz): üretenler lehine, kullananlar aleyhine olabilir

❓ BELİRSİZ
• Tüm yazılar tek yayıncıdan; bağımsız doğrulama yok.
• Fiyat etkisi ölçülmedi; baskı yönü genel kuraldır.

🔗 Radar: https://karar.truecost.lol/agents/
🩺 Sistem: https://karar.truecost.lol/agents/#/saglik
Al/sat önerisi değildir.
```

### 3. Failed or incomplete scan day

<!-- example: failed -->
```text
📰 GÜNLÜK HABER ÖZETİ · 27.12.2026
26.12 21:00 → 27.12 21:00 (TSİ)

⚠️ Sistem kısmen çalıştı
Planlı tarama: 3 beklenen → 1 yarım · 1 başarısız · 1 kayıt yok
• Emtia Defteri: başarısız — site haritası okunamadı
• Emtia Defteri: yarım — bazı sayfalar okunamadı
Yeni yazı: 3 · 1 kesik
Analiz: 0/2
AI kotası beklemede (27.12 23:00'e kadar).
İşleme: 1 özet başarısız
Hata veren iş: eye ×1, radar-sync ×1
⚠️ Senkron eski (son: 26.12 20:40).
⚠️ Dünkü özet teslim edilemedi.

📊 GÜNDEM
• Alüminyum 1 yazı · olay ?
• Bakır 1 yazı · olay ?
• Petrol 1 yazı · olay ?

🔎 GELİŞMELER
Analiz olmadığı için gelişme seçilemedi.

📄 ANALİZ EDİLMEMİŞ BAŞLIKLAR
(kelimeyle seçildi; önemi değerlendirilmedi)
• Alüminyuma ek gümrük vergisi gündemde
↳ #9 Emtia Defteri: https://www.emtiadefteri.com/ornek-2/
• Bakır madeninde grev kararı
↳ #8 Emtia Defteri: https://www.emtiadefteri.com/ornek-1/

❓ BELİRSİZ
• Eksik tarama var; gündem eksik olabilir.
• Tüm yazılar tek yayıncıdan; bağımsız doğrulama yok.

🔗 Radar: https://karar.truecost.lol/agents/
🩺 Sistem: https://karar.truecost.lol/agents/#/saglik
Al/sat önerisi değildir.
```
