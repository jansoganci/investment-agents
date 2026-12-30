---
belge: Sözlük (kilit)
tarih: 2026-10-03
durum: kilit
yayinla: hayir
---

# Sözlük — kilitli adlar

Dokümanlar İngilizceye dönerken **sağ sütun tek addır**. Aynı şeye ikinci bir İngilizce kelime yazılmaz.
Sol sütun eski Türkçe addır. `YOL_HARITASI_v2.md`, `TASINANLAR.md`, `BAGLAM.md`, `docs/archive/DIS_INCELEME_PROMPT.md` ve `AGENTS.md` sağ sütunu kullanır. `docs/archive/reviews/review_prompt_v1_EN.md` modellere verilen ilk İngilizce metindir; gövdesi değiştirilmez. Dış inceleme cevapları `docs/archive/reviews/` altında; aslı değiştirilmez, çeviri ayrı dosyaya.

Bu dosya sadece kilit. Klasörler, deneme kodu ve diğer dokümanlar bu adımda değişmedi.
Yeni kod sağ sütunu kullanır. Deneme kodu (`ajanlar/analiz/prototip/`, `ajanlar/teknik/backtest/`) bugünkü Türkçe dizgileri taşır; o dizgiler ayrı bir kod işinde değişir.

Bölüm numarası kalır. Dosyalar birbirine "3. bölüm" diye bağlanır, başlık cümlesiyle değil.

**Karar (2026-10-04): sistemin bütün çıktıları ve komutları İngilizce** (karne, rapor, Pazar özeti, Telegram). Dokümanlardaki Türkçe tırnaklı örnekler son tablodaki İngilizce karşılıklarıyla okunur.

Çevrilmeyen özel adlar: Emtia Defteri, Dragonomi, Hermes, Telegram, İş Bankası, BES, Selçuk Gönençler, SEC etiket adları (`Revenues` gibi).

## Hisse kartı — alanlar

Kart dosyası: `karne.md` → `card.md`. Drive kökü: `Yatirim/` → `Investing/`.

| Şimdi | İngilizce | Değerler |
|---|---|---|
| `hisse` | `ticker` | sembol, örn. XYZ |
| `sirket` | `company` | |
| `borsa` | `exchange` | NYSE, NASDAQ; ileride HKEX, SSE, SZSE |
| `ulke` | `country` | |
| `sektor` | `sector` | aşağıdaki 11 GICS adı |
| `alt_sektor` | `subsector` | |
| `durum` | `status` | `candidate` · `watching` · `archived` |
| `portfoyde` | `in_portfolio` | `yes` · `no` |
| `tur` | `lynch_type` | aşağıdaki Lynch türleri |
| `sinif` | `grade` | `solid` · `mid` · `weak` · `unclear` |
| `son_kayit` | `last_entry` | tarih |
| `tarih` | `opened` | ilk kayıt, değişmez |
| `yayinla` | `publish` | `yes` · `no` |

Eski değer → yeni değer: `aday` → `candidate` · `takipte` → `watching` · `arşivde` → `archived` · `evet` / `hayır` → `yes` / `no` · `sağlam` / `SAĞLAM` → `solid` · `orta` / `ORTA` → `mid` · `zayıf` / `ZAYIF` → `weak` · `belirsiz` / `BELİRSİZ` → `unclear`.

Yeşil liste ayrı alan değil: `status = watching` ve `grade = solid`.

Hisseyi kim ekledi (`added_by`): yazılardan geldi → `counter` · ben ekledim → `user` (ekranda "added by me").

`belirsiz` iki yere ayrıldı. Sınıf değeri `unclear` kalır. Karttaki eksik listesinin alan adı `gaps` olur (aşağıda).

## Kayıt başlığı

Kalıp: `## <date> · <record> · <who> [· <source>]`

Köşeli parantez isteğe bağlı. `fundamental` kaydında kaynak olur (ör. `2025 annual (10-K)`). `research` ve `note` kaydında olmaz.

| Şimdi | İngilizce |
|---|---|
| `araştırma` | `research` |
| `temel analiz` | `fundamental` |
| `not` | `note` |
| `2. ajan` | `agent_2` |
| `3. ajan` | `agent_3` |
| `kullanıcı` | `user` |
| Hikâye | Story |
| Özet | Summary |
| Tez — neden sahip olunur / tezi bozacak 3 şey | Thesis |
| Önceki kayda göre ne değişti | What changed |

`### Thesis` altında iki parça olur: neden sahip olunduğu (en çok 3 madde) ve tezi bozacak 3 şey. Başlık kısa kalır; kod `### Thesis` satırını arar.
2026-12-11'den beri yazılan ilk tezlerde bu iki parçanın önünde bir `Moat:` satırı (ve alıntı varsa `Evidence:` satırı) durur; eski tezler olduğu gibi kalır.

## Kartın içindeki YAML

| Şimdi | İngilizce | Not |
|---|---|---|
| `puan` | `score` | |
| `kriterler` | `criteria` | |
| `bahsedilme` | `mentions` | |
| `ton` | `tone` | |
| `neden` | `reason` | |
| `kaynak` | `source` | |
| `rapor` | `report` | |
| `donem_sonu` | `period_end` | |
| `adres` | `url` | |
| `veri_tarihi` | `as_of` | |
| `olculer` | `measures` | |
| `deger` | `value` | |
| `renk` | `mark` | `good` · `mid` · `weak` (`iyi` / `orta` / `zayif`) |
| `belirleyici` | `decisive` | `yes` · `no` |
| `birim` | `unit` | |
| `xbrl` | `xbrl` | SEC etiket adı, çevrilmez |
| `serbest_nakit` | `free_cash` | |
| `hisseyle_maas` | `stock_comp` | hisseyle ödenen maaş |
| `fiyat` | `price` | |
| `peg` | `peg` | |
| `lynch_temettu_orani` | `lynch_dividend_ratio` | |
| `nakit_verimi` | `fcf_yield` | |
| `uyarilar` | `warnings` | |
| `kod` | `code` | örn. U1 |
| `ad` | `name` | |
| `alinti` | `quote` | |
| uyarıdaki `tur` | `flag_kind` | `company_specific` · `general_risk` (`sirkete_ozel` / `genel_risk`) |
| uyarıdaki `durum` | `flag_status` | `open` · `closed` |
| `belirsiz` (liste) | `gaps` | sınıf değeri `unclear` ile aynı kelime değil |

Fiyat satırındaki yargı kelimeleri: `cazip` → `attractive` · `makul` → `fair` · `pahalı` → `expensive`. Hesaplanamayan ölçü: `not_computed`.

## 10 ölçü — alan adları

| # | Şimdi | İngilizce |
|---|---|---|
| 1 | Gelir büyümesi | `revenue_growth_3y` |
| 2 | Marj istikrarı | `margin_stability` |
| 3 | Faaliyet marjı | `operating_margin` |
| 4 | Sermaye getirisi | `capital_return` |
| 5 | Nakde dönüşüm | `cash_conversion` |
| 6 | Faiz karşılama | `interest_cover` |
| 7 | Borcu kaç yılda öder | `debt_years` |
| 8 | Hisse sayısı değişimi | `share_count` |
| 9 | Brüt kâr büyümesi | `gross_profit_growth` |
| 10 | Kasadaki para kaç yıl yeter | `cash_runway` |
| T | Temettü nakitle karşılanıyor | `dividend_cover` |
| — | Borç (6 + 7 birlikte) | `debt` |
| A4 | Sermaye yoğunluğu: yatırım harcaması ÷ gelir ve 3 yıllık yönü (işaretsiz, nota girmez; kural 56) | `capital_intensity` |

## Lynch türü (`lynch_type`)

| Şimdi | İngilizce |
|---|---|
| Hızlı büyüyen | `fast_grower` |
| İstikrarlı dev | `stalwart` |
| Yavaş büyüyen | `slow_grower` |
| Döngüsel | `cyclical` |
| Kârsız | `unprofitable` |
| Toparlanan (1. sürümde yok) | `turnaround` |
| Varlık zengini (1. sürümde yok) | `asset_play` |

Küçülme notu bugün `ORTA (küçülme kuralı)`. Yeni ad: `mid` ve ayrıca `shrink_rule: yes`.

## Bayraklar (`flags`, sınıfı değiştirmez)

| Şimdi | İngilizce | Ne zaman |
|---|---|---|
| tek seferlik | `one_off` | işletme nakdi 2 yılda %30'dan çok düştü ama net kâr arttı; ya da satış kazancı faaliyet kârının çoğunu açıklıyor |
| nakit düşüyor | `fcf_falling` | son yıl serbest nakit eksi ve 3 yıldır düşüyor |
| yatırım harcaması artıyor | `capex_rising` | yatırım harcaması ÷ gelir 3 yılda 5 puan ya da daha çok arttı (A4, kural 56) |
| veri kontrol | `data_check` | likit %50'den, borç %30'dan fazla değişti; borç adayları uyuşmuyor; bölünme Yahoo ile teyit edilmedi |
| sınırda | `borderline` | değer eşiğe %10'dan yakın |
| eski veri | `stale_data` | SEC'in verisi en yeni raporu henüz içermiyor: rakamlar bir önceki rapordan (yol haritası kural 43) |
| finans kolu uyarısı | `finance_arm` | borç, şirketin müşterilere kredi veren koluyla karışık (Deere, Ford tipi); borç ölçüleri gerçekte olduğundan kötü görünebilir (yol haritası kural 49) |
| kira ağırlıklı | `lease_heavy` | bilgi satırı: kira dahil borç |
| satın almacı | `acquisitive` | bilgi satırı: satın almalara harcanan para |
| borçsuz | `debt_free` | bilgi satırı: borç kalemi bildirilmedi, borç 0 sayıldı (varsayım; kullanılmayan kredi limiti borç değildir) — kart YAML'ında `debt.parts.assumed` |

Hızlı büyüyen güvenlik kuralı: `fast_grower_safety` (faaliyet marjı ❌ + nakit yakıyor → `solid` olamaz).

## 4. ajan ve çeyreklik

| Şimdi | İngilizce |
|---|---|
| son 4 çeyrek (kayan yıl) | `ttm` |
| yeni paranın yönü | `new_money_rank` |
| düşüş alarmı | `drop_alert` |
| pahalı | `expensive` (PEG > 3 veya nakit verimi < %1, 4 hafta) |
| portföydeki ağırlık | `weight` |
| pozisyonlar tablosu (defter) | `holdings` |
| piyasa filtresi | `market_filter` |
| satışı değerlendir | `consider_selling` |
| kıyas | `benchmark` |
| gölge portföy (SPY / altın) | `shadow` |
| alımları sayan yıllık getiri | `xirr` |
| toplam servet (hisse + altın + BES) | `total_wealth` |
| %25 kuralı yüzünden önerilmedi | `weight_cap` |

## Yapay zekâ denetçi

| Şimdi | İngilizce |
|---|---|
| denetçi | `auditor` |
| kural kartı | `rule card` (dosya: `shared/auditor/cards/`) |
| rakam denetimi · yorum denetimi · satış önerisi denetimi · olay denetimi | `figure audit` · `reading audit` · `sell audit` · `event audit` |
| tutuyor / tutmuyor / bulunamadı | `pass` / `fail` / `not_found` |
| doğrulanmadı (karnede işaret) | `unverified` |
| bilinen tuzaklar | `known traps` |
| büyük denetim (6 ayda bir) | `big review` |

## Puanın 5 kriteri

| Şimdi | İngilizce |
|---|---|
| Bahsedilme | `mentions` |
| Ton | `tone` |
| Sektör rüzgârı | `sector_tailwind` |
| Son 1 yıl haber akışı | `news_flow` |
| Hızlı sağlık | `quick_health` |

Hızlı sağlık hesaplanamazsa sonuç `unclear` (nötr 1 puan). Bu, sınıf değeriyle aynı kelimedir; alan adı `quick_health`.

## GICS 11 ana sektör

Resmî İngilizce ad. Hiçbiri uymazsa `other` (`diğer`).

| Şimdi | İngilizce |
|---|---|
| Enerji | Energy |
| Malzeme | Materials |
| Sanayi | Industrials |
| Zorunlu olmayan tüketim | Consumer Discretionary |
| Zorunlu tüketim | Consumer Staples |
| Sağlık | Health Care |
| Finans | Financials |
| Bilgi teknolojisi | Information Technology |
| İletişim hizmetleri | Communication Services |
| Kamu hizmetleri | Utilities |
| Gayrimenkul | Real Estate |

Alt sektör listesi henüz yazılmadı. Örnekler kilit: Havacılık → Aviation · Yarı iletken → Semiconductors · Yapay zekâ → Artificial intelligence · Lityum → Lithium.

Kapsam dışı iş modeli etiketi: banka → `bank` · sigorta → `insurance` · REIT → `reit` · gelirsiz şirket → `pre_revenue` · kamu hizmetleri (dağıtım) → `utility`. Alan adı: `out_of_scope` (`stocks` tablosunda; boş = kapsamda; karar 2026-10-05).

## Ajanlar ve klasörler

Bugünkü klasör adı durur. Sağ sütun, çeviride ve yeni kodda kullanılacak ad. Yeni kod doğrudan sağ sütundaki klasörlere yazılır; `ajanlar/` arşiv olarak kalır (karar: 2026-10-04).

| Şimdi | İngilizce ad | İleride klasör |
|---|---|---|
| 1. Göz | Eye | `agents/eye` |
| 1B. Sayaç | Counter | `agents/counter` |
| 2. Araştırma | Research | `agents/research` |
| 3. Analiz | Analysis | `agents/analysis` |
| 4. Portföy (eski: Teknik) | Portfolio | `agents/portfolio` |
| Radar: numarasız katman, Eye ile Research arasında; haberleri aranabilir kılar (karar: 2026-12-30, önce: yapılandırma) | Radar | `shared/radar` |
| 5. Yorum (ilk sürüm yazıldı, canlı değil; karar: 2026-12-30) | Interpretation | `agents/interpretation` |
| `ortak/` | shared | `shared/` |
| `ajanlar/` | agents | `agents/` |
| `ayarlar.yaml` | settings | `settings.yaml` (dosya ilk kodla oluşturulur) |

## Tablolar

| Şimdi | İngilizce |
|---|---|
| `hisseler` | `stocks` |
| `haberler` | `articles` |
| `etiketler` | `tags` |
| `emtia_bagi` | `commodity_links` |
| `puanlar` | `scores` |
| `eksik_veri` | `missing_data` |
| `finansallar` | `financials` |
| `fiyatlar` | `prices` |
| `sinyaller` | `signals` |
| `calismalar` | `runs` |
| haftalık portföy satırı | `snapshots` |
| altın / BES girişleri | `other_assets` |
| kart kayıtları (not + tez durumu) | `card_entries` |
| denetçi sonuçları | `audits` |
| komut kaydı | `command_log` |
| Telegram'dan ayarlar (ör. model) | `settings` |
| onaylı alt sektörler | `subsectors` |

`tags` satırı: tür → `kind` (`company` · `commodity` · `sector` · `region` · `other`; faz 4–6 adları aşağıda) · karşılık → `maps_to` · borsa → `exchange` · ülke → `country` · ana sektör → `sector` · alt sektör → `subsector`.

`commodity_links`: şirket → `company` · emtia → `commodity` · rol → `role` (`producer` · `user`) · kaynak → `source`. Üretici → `producer`. Kullanıcı → `user`.

`missing_data` durum: `açık` → `open` · `isim eklendi` → `tag_added` · `gerçekten yok` → `absent`.

`runs` sonuç: `tamam` → `ok` · `hata` → `error`.

`articles` işaretleri: detaylı okundu → `read_deep` · metin eksik → `text_missing`.

`signals` durumu: bekliyor → `pending` · bitti → `done`.

`card_entries` tez durumu (`thesis_status`): sağlam → `intact` · bozuldu → `broken` · izle → `watch`.

Hendek (`card_entries`, 2026-12-11; yalnız yeni tez yazılan girişte, başka yerde boş):
- müşteri (`moat_customer`): tüketici → `consumers` · şirketler → `businesses` · devlet → `governments` · karışık → `mixed`
- tür (`moat_kind`): marka → `brand` · geçiş maliyeti → `switching_cost` · ağ etkisi → `network` · maliyet avantajı → `cost_advantage` · ölçek → `scale` · lisans / düzenleme → `licence` · patent / teknoloji → `technology` · görünür hendek yok → `none`
- sonuç (`moat_status`): gösterildi (alıntı dosyada, rakamlar destekliyor) → `shown` · iddia var, rakamda görünmüyor → `claimed` · gösterilmedi (hendek yok ya da alıntı dosyada yok) → `none`

Satış sorusu (`sell_questions`, 2026-12-13, D3): durum (`status`) açık → `open` · satmıyorum, tarihte tekrar sor → `kept` · kapandı → `closed`; kapanma nedeni (`closed_why`) satıldı → `sold` · tetik kalktı → `trigger_gone` · yeni tetik yerini aldı → `replaced`; tetik (`trigger`) `agents/analysis/sell.py` ile aynı: `thesis_broken` · `grade_weak` · `mid_after_solid`; neden → `keep_reason`, tekrar sorulacağı gün → `ask_again`.

`holdings` satır türü: alış → `buy` · satış → `sell` · temettü → `dividend` · bölünme → `split`.

Geri alınan satır (`/undo`) silinmez, işaretlenir: geçersiz → `void`.

`other_assets` türü: altın alımı (gram + TL gram fiyatı) → `gold` · BES (aylık ödeme + toplam tutar, TL) → `bes`.

## Drive yolları

| Şimdi | İngilizce |
|---|---|
| `Yatirim/` | `Investing/` |
| `Gelen/` | `Inbox/` |
| `Haftalik/` | `Weekly/` |
| `Yedek/` | `Backup/` |
| `Hisseler/<KOD> - <Şirket adı>/` | `Stocks/<TICKER> - <Company name>/` |
| `karne.md` | `card.md` |
| `raporlar/` | `filings/` |
| ana Mac'in deneme klasörü (yalnızca Mac yazar; gerçek `Investing/`'e yalnızca Air yazar) | `Investing-dev/` |

## 5-8-13 sinyal kodları

Doküman İngilizce adı yazar. Backtest dosyası bugünkü kodu taşır; kod ayrı işte değişir.

| Bugünkü kod | İngilizce |
|---|---|
| `TEYITLI_AL` | `CONFIRMED_BUY` |
| `TEMKINLI_AL` | `CAUTIOUS_BUY` |
| `TEMKINLI_SAT` | `CAUTIOUS_SELL` |
| `RISK` | `PREPARE_EXIT` |
| `SAT` | `SELL` |

Karışık ayrı kod değil: durum değişmez, önceki pozisyon durur.

## Telegram komutları ve mesajları (İngilizce; önceki Türkçe örnekler)

| Ne | Eski Türkçe örnek | İngilizce |
|---|---|---|
| Takibe al | "XYZ'yi takibe al" | "watch XYZ" |
| Alım kaydı | "KO 10 adet 85,65$'dan aldım" | "bought 10 KO at 85.65" |
| Şimdi analiz et | "XYZ'yi şimdi analiz et" | "analyze XYZ now" (tek seferlik model: "analyze XYZ with opus-5.5") |
| Model değiştir | — | "set strong model to gpt-6-sol" |
| Uyarı kapat | "XYZ'deki U1 uyarısını kapat, çünkü …" | "close warning U1 on XYZ because …" |
| Arşiv sorusu | "arşive alalım mı?" | "archive it?" |
| Yeni alt sektör | "Yeni alt sektör eklensin mi?" | "add a new subsector?" |
| Portföy notu | "Portföye eklendi" | "Added to portfolio" |
| Harcama sorusu | "bu ay ne harcadık?" | "what did we spend this month?" |

Kesin komut listesi uygulama planında (yol haritası 10. bölüm) yazılır.

## Kod ve veritabanı adları (faz 0, 2026-10-04)

Faz 0'ın kodu bu adları getirdi. Türkçe karşılığı olmayan yeni adlar; sol sütun ne olduğunu söyler.

**Modüller (`shared/`):** `config` (settings.yaml + `.env`) · `clock` (UTC saklanır, Türkiye saatiyle gösterilir) · `db` (tablolar,
sürüm, yükseltme adımları; `python -m shared.db init | upgrade | info`) · `backup` (gece kopyası) · `runlog` (`runs` satırı) ·
`notify` (işin yazdırdığı mesaj) · `drive` (`Investing/` yolları; `python -m shared.drive test`) · `commands` (Hermes'in komut
listesi) · `ask` (serbest sorular için salt-okur yol).

**`.env` yolları:** Drive kökü → `DRIVE_DIR` · veri klasörü (isteğe bağlı) → `DATA_DIR`.

**Dosyalar:** veritabanı → `investment-agents.sqlite` · yedek → `Backup/investment-agents-YYYY-MM-DD.sqlite` · yükseltme öncesi
kopya → `<veri klasörü>/pre-upgrade/` · Drive test dosyası → `Inbox/drive-test-YYYY-MM-DD-HHMM.md` · `/setcommands` metni →
`docs/telegram_setcommands.txt`.

| Ne | Ad |
|---|---|
| her tabloda: kayıt zamanı (UTC) | `created_at` |
| hisseye bağlantı (iç numara) | `stock_id` (`commodity_links`'teki `company` budur) |
| kaydı yaratan komutun numarası | `command_id` |
| geri alındı mı / hangi komutla | `void` (0 / 1) · `voided_by` |
| `runs`: iş adı · başladı · bitti · dolar · hata | `job` · `started_at` · `ended_at` · `cost_usd` · `error` |
| `runs` durumu (yeni değer) | çalışıyor → `running` (`ok` / `error` aynı) |
| `command_log`: komut · argümanlar · ne değişti · hedef tablo / satır · durum | `command` · `args` · `summary` · `target_table` / `target_id` · `status` (`done` / `void`) |
| `articles`: site · başlık · yayın zamanı · tek cümle · tam metin | `site` · `title` · `published_at` · `sentence` · `full_text` |
| `tags` kaynağı | `source` (`ai` / `user`) |
| `scores`: hafta · toplam · gerekçeler (JSON) | `week` · `score` · `reasons` |
| `missing_data`: yıl · rakam · denenen adlar | `year` · `figure` · `names_tried` |
| `financials`: dönem sonu · dönem türü · form · rakam · değer · birim · etiket · başvuru no · kaynak | `period_end` · `period_type` (`annual` / `quarter` / `ttm`) · `form` · `figure` · `value` · `unit` · `xbrl` · `filing` · `source` (`sec` / `user`) |
| `prices`: sembol · gün · kapanış · düzeltilmiş kapanış · para birimi | `symbol` · `date` · `close` · `adj_close` · `currency` |
| `signals`: tür · gün · ayrıntı | `kind` · `date` · `detail` |
| `holdings`: adet · fiyat · masraf · tutar · bölünme oranı | `quantity` · `price` · `fee` · `amount` · `split_ratio` |
| `other_assets`: gram · TL gram fiyatı · TL ödeme · TL toplam · kur | `grams` · `price_try` · `payment_try` · `total_try` · `usdtry` |
| `snapshots`: hafta sonu · hisse değeri · konan · geri alınan · getiri % · SPY gölge · altın gölge · altın · BES · hedef payı | `week_end` · `stock_value` · `put_in` · `got_back` · `return_pct` · `spy_shadow` · `gold_shadow` · `gold_value` · `bes_value` · `goal_share` |
| `card_entries`: kayıt · kim | `record` · `who` (kayıt başlığındaki değerler) |
| `audits`: denetim türü · sonuç · model | `audit` (`figure` / `reading` / `sell` / `event`) · `result` · `model` |
| `settings` (Telegram'dan): anahtar · değer | `key` · `value` (en son geçerli satır kazanır; boş değer = varsayılana dön) |

## Kod ve veritabanı adları (faz 1, 2026-10-05)

**Modüller:** `shared/sec` (SEC istemcisi; `facts` rakamları izleriyle okur; `synonyms` eş ad listeleri ve borç grupları) ·
`shared/sectors` (SIC → sektör tablosu, döngüsel SIC listesi, kapsam dışı SIC listesi) · `shared/prices` (tek fiyat işi;
`yahoo` Yahoo istemcisi) · `agents/analysis` (`measures` 10 ölçü + tür + sınıf + bayraklar + fiyat satırı; `card` kart yazıcısı;
`run` uçtan uca çalıştırma ve haftalık "yeni rapor var mı?" kontrolü). Komutlar: `shared/commands/stocks.py`.
Örnek veri: `tests/fixtures/sec/`, `tests/fixtures/yahoo/` (her dosyada `_meta`: kaynak ve tarih).

**`settings.yaml`:** sektör düzeltmesi → `sector_overrides` (ticker: sektör).

**Rakam adları** (`financials.figure` ve `/data`): satış → `revenue` · satış maliyeti → `cost` · brüt kâr → `gross` ·
faaliyet kârı → `operating` · vergi öncesi kâr → `pretax` · vergi → `tax` · net kâr → `net` · faiz gideri → `interest` ·
net faiz geliri → `net_interest_income` · faiz geliri → `interest_income` · işletme nakdi → `op_cash` · yatırım harcaması → `capex` ·
hisseyle ödenen maaş → `stock_comp` · ödenen temettü → `dividends` · hisse başı kâr (seyreltilmiş) → `eps` ·
hisse sayısı (seyreltilmiş ortalama) → `shares` · satış kazancı → `gain_on_sale` · satın almalar → `acquisitions` · nakit → `cash` ·
kısa vadeli yatırımlar → `short_term_investments` · menkul kıymetler → `marketable_securities` · kısmi kısa vadeli yatırım adı →
`short_term_investments_partial` · toplam varlık → `assets` · kısa vadeli borçlar (yükümlülük) → `current_liabilities` ·
toplam yükümlülük → `liabilities` · kira yükümlülüğü → `leases` · borç (grup toplamı) → `debt` · likit varlık (parçaların toplamı) → `liquid`.

| Ne | Ad |
|---|---|
| `financials.period_type` için son 4 çeyrek | `ttm` (`annual` yıllık rapor) |
| eksik veri ve `/data` yıl adı | `2025` (yıllık) · `TTM 2026-06-28` (son 4 çeyrek) |
| `prices`: o günün temettüsü · bölünme oranı | `dividend` · `split_ratio` (10'a 1 → 10; 1'e 8 ters → 0.125) |
| `financials`: kaydı yaratan komut · geri alındı mı | `command_id` · `void` / `voided_by` |
| `card_entries`: kaydın dayandığı rapor (başvuru no) | `filing` |
| `command_log`: değişikliğin yerine geçtiği eski hâl (JSON) | `before` |
| kart kaydı başlığındaki kaynak | `2025 annual (10-K)` · `last 4 quarters to 2026-06-28 (10-Q)` |
| kart YAML'ı: ek alanlar | `source.filing` · `price.price` · `free_cash.currency` · `free_cash.path_5y` (son 5 yılın serbest nakdi) · `price.market_value` · `price.pe` · `price.fcf_yield_latest` · `price.verdict` · `free_cash.average_3y` · `liquid` / `debt` (`value` + `parts`) · `info` (bilgi satırları: `lease_heavy`, `acquisitive`, `debt_free`, Yahoo notları) · `warnings[].detail` · kapsam dışında `out_of_scope` + `sic` |
| hesaplanamayan değer (kartta) | `not_computed` |


## Kod ve veritabanı adları (faz 2, 2026-10-06)

**Modüller:** `shared/ai` (tek yapay zekâ istemcisi: sağlayıcı sırası, `/model` üstüne yazması, maliyet kaydı, aylık sınır; `fake` testler
için; `python -m shared.ai ping`) · `shared/auditor` (denetçi: ortak motor + `cards/figure.md`, `reading.md`, `sell.md` kural kartları;
`testset` hata kümeleri; `python -m shared.auditor testset`) · `shared/sec/filing` (bir raporun metni, alıntıyı kelimesi kelimesine
doğrulama, yapay zekâya gidecek parçalar) · `agents/analysis/ai` (neden cevapları, ilk tez, tez kontrolü, düşüş uyarısı kontrolü,
denetçi çağrıları) · `agents/analysis/sell` (satmayı düşün tetikleri) · `agents/analysis/ask` (eksik rakam isteği) ·
`agents/analysis/modeltest` (güçlü model testi). Komutlar: `shared/commands/cards.py`, `shared/commands/aicmds.py`.

**Veritabanı (sürüm 4):** `ai_calls` (her yapay zekâ çağrısı: `run_id`, `stock_id`, iş, sağlayıcı, model, `input_tokens`, `output_tokens`, `cost_usd`, `estimated` (varsayılan fiyatla sayıldı), `outcome` = `ok` / `refused` / `cut` (faturalanıp reddedilen çağrı)) ·
`audits.filing` · `card_entries.unverified` · `missing_data.asked_at` / `reminded_at`.

**Kart:** uyarı kodu (`U1`…) bir koşulu tanır ve her girişte aynı kalır; kapatılmış uyarı `flag_status: closed` · uyarının `kind` alanı
(`company_specific` / `general_risk`) yapay zekâ cevabından gelir · `thesis_status` (`intact` / `broken` / `watch`) · `unverified: yes`
(denetçi karşı çıktı) · `sell_suggestion` (`trigger`, `status: sent | held`) · `audits` özeti · `thesis_check`.
Satmayı düşün tetikleri: `thesis_broken` · `grade_weak` · `mid_after_solid`.

**`settings.yaml`:** `ai` (alıntı ve parça sınırları, denetim örneklemesi) · `pricing` (milyon token başına dolar) · `model_aliases`
(`opus-5.5` gibi kısa adlar). **`.env`:** `ANTHROPIC_API_KEY` · `DEEPSEEK_API_KEY` · `OPENAI_API_KEY` · `OPENROUTER_API_KEY`.

**Faz 2 denetimi sonrası eklenenler (2026-10-06):** kartta `warnings[].key` (uyarının kimliği: tutarlar maskelenir, yıllar kalır) ve
`warnings[].answer` / `quote` / `kind` · `measures.<ad>.why` (zayıf ölçünün cevabı) · `thesis_check` · `runs` iş adları: `analysis`,
`auditor_testset`, `modeltest` (ve `ai_calls.job = ping`) · `settings` tablosunda anahtar `model.<iş>` · `settings.yaml`: `pricing.default`
(fiyatı olmayan model için temkinli fiyat), `ai.excerpt_chars`, `ai.min_quote_chars`, `ai.audit_sample`, `ai.max_tokens`, `ai.timeout_s` ·
denetçi ve yazar **farklı model ailesinden** olur (`shared.ai.family`) · satış önerisi durumları: `sent` / `held` (nedenleri: denetçi karşı
çıktı · teyit edilemedi · denetim çalışamadı).

## Kod ve veritabanı adları (faz 3, 2026-10-09)

**Modüller (`agents/portfolio`):** `ledger` (defter: alım / satış satırları, kodun eklediği temettü ve bölünme, pozisyon ve ortalama
maliyet) · `marketdata` (`prices` satırları bugünün hisse sayısına göre; SPY'nin temettüyle yeniden yatırım endeksi; gram altın;
USD/TRY) · `value` (değer, ağırlık, kâr / zarar, gölgeler, getiri, toplam servet) · `watch` (düşüş alarmı, pahalılık takibi, yeni
para sıralaması) · `block` (portföy bloğu) · `run` (haftalık çalışma ve `/portfolio`). Komutlar: `shared/commands/portfolio.py`.
`python -m agents.portfolio` (haftalık) · `python -m agents.portfolio --show` (son kapanışlarla blok).

**Veritabanı (sürüm 5):** `valuations` (pahalılık takibinin haftalık rakamları: `week_end`, `close`, `peg`, `fcf_yield`,
`expensive` (0 / 1), `card_date` — rakamların geldiği kart kaydı).

| Ne | Ad |
|---|---|
| 4. ajan (kart notunda) | `agent_4` (`## <tarih> · note · agent_4`; yalnızca pahalılık uyarısı) |
| haftanın cuma günü (haftalık çalışmanın kapanışı) | `week_end` |
| hissenin şimdiki hisse sayısına göre fiyat | bugünün tabanı (today's basis) |
| SPY'nin temettüsü yeniden yatırılmış endeksi | toplam getiri endeksi (total-return index) |
| yeni para sıralamasının 3 şartı | `below_high` · `thesis_intact` · `price_fair` |
| `signals.detail` (yeni para) | `rank` · `would_rank` · `score` · `conditions` · `drop` · `weight` · `expensive_4_weeks` |

## Kod ve veritabanı adları (faz 4–6, 2026-10-14)

**Modüller:** `agents/eye` — `http` (nazik istek, çerez yalnızca kendi sitesine) · `sites` (`SITES`: `emtia`, `dragonomi`) · `sitemap` · `extract` (yazı gövdesi, kilit
tespiti) · `store` · `run` (bir geçiş) · `sentence` (tek nötr cümle) · `inbox` · `tags` (etiket sınıflama, SEC kontrolü) · `modeltest` · `session_check` ·
`set_cookie`. `agents/counter` — `count` · `block`. `agents/research` — `health` · `tailwind` · `score` · `reading` · `news` · `page` · `run`.
`shared` — `summary` · `alerts` · `sunday`. Komutlar: `/tag` · `/subsector` · `/candidates` · `/summary`.
Hermes işleri (`docs/SCHEDULE.md`): `prices` · `backup` · `eye` · `alerts` · `sunday`.

**Veritabanı (sürüm 6–10):**
- `eye_seen`: `url` · `site` (`emtia` / `dragonomi`) · `seen_at` · `how` (`baseline` ilk geçişte kaydedilen, okunmayan · `read` · `text_missing` paywall'a takılan,
  bir daha denenmez · `glossary` sözlük yazısı · `gone` 404 / 410).
- `tags`: `kind` (`company` · `commodity` · `sector` · `region` · `other`) · `status` (`confirmed` / `waiting` — SEC kontrolünü geçemeyen, benim `/tag`'ımı bekler) · `us_listed` (0 / 1) ·
  `note` (neden beklediği). `subsectors.void`.
- `counts` (Sayaç, her koşu yeni satırlar ekler): `run_at` · `kind` (`stock` · `non_us` · `commodity` · `sector`) · `key` · `label` · `posts_7d` · `posts_30d` · `rank` ·
  `has_card` · `points` (2. ajanın `mentions` puanı). Hiç satır yazmayan koşu `runs` tablosundan anlaşılır.
- `readings` (2. ajanın yazı okuması): `article_id` · `ticker` · `tone` (`positive` / `negative` / `neutral`) · `about` · `kind` (`event` / `general_comment`) · `quote` · `model`;
  `articles.read_deep` · `articles.text_missing` · `articles.companies` (JSON list of the companies found in the text; NULL = not asked, `[]` = none).
- `news_events`: `ticker` · `week` · `summary` · `event_date` · `source_url` · `quote` · `scope` (`company_specific` / `general_risk`) · `class` (`serious_negative` ·
  `important_positive` · `other`) · `serious_type` · `status` (`confirmed` · `not_confirmed` · `not_checked`) · `note` · `audit_id`.
- `stocks.commodity_checked` (emtia bağının aranma tarihi) · `scores` (hisse + hafta tekil) · `commodity_links` (hisse + emtia tekil; rol `producer` / `user`).
- `alerts_sent`: `key` (`grade_drop:` · `solid:` · `drop:` · `audit:` · `spend:` + kimlik) · `sent_at` · `text` — her uyarı bir kez gider.
- `price_corrections` (veritabanı 18, 2026-12-19): `symbol` · `date` · `field` (`close` · `adj_close` · `dividend` · `split_ratio` · `event_class` · `void`) · `value` · `status` (`applied` · `pending`) · `reason` (`late_fill` · `provider_revision` · `wrong_date` · `weekend_bar` · `classified`) · `observed_on` — yalnız eklenir; `prices_effective` görünümü okuyucuların gördüğü değeri verir. Olay sınıfı (`event_class`): `split` · `distribution` · `unverified`.
- Kart verisi `price`: `valuation_as_of` · `fx_as_of` · `reasons` (kodlar `agents/analysis/valuation.py` `REASONS`) · `fcf_window` (`latest_end` · `latest_basis` · `years`); dışa aktarımda şema 6 `financials.valuation` (`as_of` · `fx_as_of` · `reasons`); büyüme satırında `reason: perimeter_change`.

**Ayarlar (`settings.yaml`):** `eye.skip_sites` · `counter` (`window_days` · `long_days` · `top` · `card_mention_bar` · `mention_points`) · `research` (`web_search_uses` ·
`commodity_search_uses` · `event_max_age_days` · `positive_max_age_days` · `page_max_bytes`) · `commodity_symbols` · `warnings` · `hours` (yalnızca not).

| Ne | Ad |
|---|---|
| Eye'ın bir sitenin ilk geçişi (adresleri görülmüş yazma) | baseline |
| paywall'a takılan sayfa | `text_missing` |
| üst üste 5 kilitli sayfa → "çerez bitmiş olabilir" uyarısı | `COOKIE_WARN_AFTER` (`agents/eye/run.py`) |
| büyük sıçramadan sonra eski adresleri "görüldü" işaretleme | `skipped` (`--accept-many`) |
| bir sitenin hiç dokunulmaması | `skip_sites` |
| 90 günden eski olumlu haber puan vermez | `positive_max_age_days` |
| eksik sektör / fiyat | `unclear` = 1 puan (`tailwind`) |
| yapay zekâ çağrısı jeton sınırında kesildi | `outcome` `cut` (`AIError.only_cut`) |

## Kod ve veritabanı adları (sabah bülteni, 2026-10-28)

Kurallar: yol haritası "Morning bulletin"; yapım: `docs/BULLETIN_PLAN.md`.

| Ne | Ad |
|---|---|
| sabah bülteni (hafta içi 08:15, Türkçe) | `bulletin` |
| bültenin Drive klasörü (`Bulletin/YYYY-MM-DD.md`) | `Bulletin/` |
| bültenin kod paketi · çalıştırma | `shared/bulletin` · `python -m shared.bulletin` |
| DeepSeek web araması | `shared/search` (`search()`, `Hit`, `SearchError`) · `python -m shared.search "…"` |
| saklanan bültenler (sürüm 11) | tablo `bulletins` |
| Japonya 10 yıllık getiri (Maliye Bakanlığı dosyası) | `JP10Y` (`prices.source` `mof`) · `shared/prices/mof.py` |
| rakam tablosu (son kapanış, 1 ay ve gün değişimi) | `shared/bulletin/market.py` · `python -m shared.bulletin --market` |
| bülten malzemesi (parça numaraları) | `shared/bulletin/gather.py` · `P<n>` yazı · `W<n>` web sonucu · `F<n>` SEC başvurusu · `E<n>` bilanço tarihi · `python -m shared.bulletin --gather` |
| bülten taslağı: madde, kaynak numaraları, bayraklar | `shared/bulletin/write.py` (`Item`, `Draft`) · `check.py` · `translate.py` · `python -m shared.bulletin --draft` |
| bir maddenin rakamı kaynağında yok | bayrak `numbers: …` (yazıda `⚠ rakam doğrulanamadı`) |
| Türkçe çevirinin rakamları İngilizce maddeyle uyuşmuyor | `turkish_flag` (`çeviri kontrolü` · `çeviri eksik` · `çeviri yapılamadı`) |
| bir bir hisse maddesinin kartın "tezi bozan" maddelerinden birine dokunması | `thesis_point` 1–3 |
| bülten metni (şablon) | `shared/bulletin/render.py` · kaynak etiketleri `ED` (Emtia Defteri) · `DR` (Dragonomi) · `W` (web) + bağlantı numarası, ör. `[ED2, W1]` |
| bülten işi: kur, kaydet, bas | `shared/bulletin/run.py` · `python -m shared.bulletin [--force \| --dry \| --show]` · tablo `bulletins` (`void` = yeniden kurulduğunda eskisi) · Drive `Bulletin/YYYY-MM-DD.md` |
| yazıcı başarısız olursa | bülten rakamlar ve kod satırlarıyla gider, kaydedilmez; bir sonraki koşu aynı pencereyi yeniden kapsar |
| istendiğinde arama + Türkçe cevap | komut `search` · `shared/commands/search.py` · kaynak etiketleri `W` `ED` `DR` · Telegram'da "ara: …" |
| Dragonomi'ye giriş bağlantısı (tek kullanımlık) ile çerez | `agents/eye/magic_link.py` · `python -m agents.eye.magic_link dragonomi '<bağlantı>'` · `DRAGONOMI_COOKIE` |
| bir arama `ai_calls` satırında | `job` `search` · `provider` `deepseek` · `model` `search` |
| istendiğinde web araması (Telegram'da "ara: …") | komut `search` |
| bir haberin kartın 3 "tezi bozan" maddesinden birine dokunması | tez etiketi (`thesis_point`) |
| rakamı kaynakta bulunamayan madde | ⚠ (`rakam doğrulanamadı`) |

**Ayarlar (`settings.yaml`):** `bulletin` (`max_searches` · `post_chars` · `market` — `label` / `symbol` / `kind: yield` · `interests` — `topic` / `query`) ·
`hours.bulletin` · `pricing.deepseek_search_per_call`.
| açık işler mesajı | `open_items` | Çarşamba 20:00: bekleyen her şey (eksik rakamlar, etiketler, belgeler); `shared/open_items.py` (yol haritası kural 52) |
| Decision Desk için haftalık dışa aktarım | `export` | `shared/export/` · `python -m shared.export --sunday \| --final \| --week YYYY-Www \| --backfill` · Drive `Export/candidates/` (`docs/EXPORT_PLAN.md`) |
| haftalık dosya | `weekly file` | `candidates/YYYY-Www.json` (ISO haftası, Türkiye tarihine göre) · `index.json` · `latest.json` |
| hafta kapandı, dosya bir daha yazılmaz | `final` | Pazartesi 00:05 işi ve `--backfill` yazar; Pazar 12:00 dosyası `final: false` |
| geriye doldurulan hafta | `backfilled` | `--backfill` ile sonradan üretilen dosya; `status` geçmişi olmadığı için boş |
| ajan kart dosyası | `card file` | `Export/cards/YYYY-Www.json` + `latest.json`: hisse kartı başına bir satır, haftalık (`docs/EXPORT_CARDS_PLAN.md`) |
| kartın açık eksik rakamları (dışa aktarımda) | `missing` | `[{figure, year, since}]`; çarşamba mesajının kuralı, elde tutulanlar bölümü olmadan; geriye doldurulan haftada `null` |
| o hafta sayaç hiç çalışmadı / çalıştı ama bir şey bulmadı | `no_run` / `empty` | `no_run` = veri yok · `empty` = herkes 0 |

## Berkshire paketi, kalan işler (2026-12-13, kurallar 58–65)

| Türkçe | Kodda | Nerede |
|---|---|---|
| denetçinin reddettiği hendek alıntısı | `rejected_quote` · `rejected_reason` · `rejected_source` | kartın `moat` bölümü (kural 58) |
| ikinci bakış (alırken) | `second_look` | `bought` önizlemesi, `shared/commands/portfolio.py` (kural 60) |
| maddi sermaye getirisi (şerefiyesiz) | `capital_return_tangible` · `goodwill` · `intangibles` | `agents/analysis/measures.py` (kural 61) |
| kısa vadeli borç kontrolü | `DebtCurrent` · `Debt.checked` | `shared/sec/facts.py` (kural 62) |
| itirazlı rakamlara bakış | `figurecheck` | `python -m agents.analysis.figurecheck KO IBM` |
| ABD 10 yıllık faiz, FCF eşikleri | `^TNX` · `fcf_thresholds` · `ten_year` | kart `price.fcf_thresholds` (kural 63) |
| sektör ağırlığı %30'u aşınca | `heavy_sectors` · `SECTOR_MAX` | portföy bloğu (kural 64) |
| ABD enflasyonu / TÜFE | `US_CPI` (FRED `CPIAUCNS`) · `TR_TUFE` (EVDS `TP.TUKFIY2025.GENEL`, `EVDS_API_KEY`) | `prices` tablosu, `shared/prices/inflation.py` |
| aylık karşılaştırma / yıllık blok | `monthly_block` · `yearly_block` | ayın ilk pazarı / ocak; `agents/portfolio/compare.py` (kural 65) |
| 5 yıl sayacı | `months_since` | "Month N of 60", ilk gerçek alımdan |

## Kod ve veritabanı adları (P1 tarama kaydı, 2026-12-27)

| Türkçe | Kodda | Nerede |
|---|---|---|
| bir kaynağın bir turdaki taraması | `eye_scans` · `outcome`: `running` / `complete` / `partial` / `failed` / `not_attempted` | `agents/eye/scanlog.py` |
| taramayı kim başlattı | `triggered_by`: `scheduled` / `unknown` · `intended_slot` · `intended_date` | `python -m agents.eye --scheduled --slot HH:MM` |
| bir taramada yeni görülen adres kümesi | `eye_candidate_sets` · `candidate_set_id` · `scanlog.members` | aynı küme bir kez saklanır |
| yeni adres (bir kez) | `eye_urls` · `url_key` (adresin SHA-256 özeti) · `safe_url` (sorgusuz) | |
| bir adresin bir taramadaki sonucu | `eye_items` · `result`: `read` / `text_missing` / `empty` / `glossary` / `gone` / `failed` / `skipped` | |
| işleme durumu | `eye_processing` · `stage`: `summary` / `companies` / `tags` / `inbox` · `status`: `pending` / `started` / `succeeded` / `succeeded_empty` / `failed` / `not_attempted` | kayıt yoksa bilinmiyor |
| sebep kodu | `reason` (sabit kod, hata metni değil) | `agents/eye/report.py` `REASONS` |
| tarama raporu | `python -m agents.eye.report today` / `week` / `errors` | yalnız okur |
| teyitli planlı tur / etiketsiz tur / kapsamı bilinmeyen saat | `Confirmed scheduled passes` / `Unlabelled passes` / `Unknown coverage` | `report.coverage` |
| günün tekil yeni adresleri | `distinct` · `occurrences` · `attempts` · `collected` · `outstanding` · `final` · `unexplained` | `report.reconcile` |
| birleşik uyarı | `WARNING` bloğu (`Result.warning`) | tur mesajı |

## Kod ve veritabanı adları (P1.1 kurtarma, 2026-12-27)

| Türkçe | Kodda | Nerede |
|---|---|---|
| yarım kalanı yeniden deneme | `recovery` · `stage`: `text` / `summary` / `companies` / `tags` / `inbox` | `agents/eye/recovery.py` |
| deneme kaydı | `eye_recovery` · `attempt` · `status`: `started` / `succeeded` / `failed` / `closed` / `not_sent` / `exhausted` | veritabanı adımı 21 |
| hakkı bitti | `exhausted` · raporda `Given up on` | |
| makalenin ilk hali | `eye_originals` | |
| deneme sınırları | `eye.recovery`: `max_attempts` · `hours_between` · `per_pass` | `settings.yaml` |


## Kod ve veritabanı adları (P2.1 radar akışı, 2026-12-27)

| Türkçe | Kodda | Nerede |
|---|---|---|
| özel haber akışının veri sözleşmesi | `radar.v1` · `batch` · `item` · `day` · `remove` | `docs/RADAR_CONTRACT.md`, `shared/radar/contract.py` |
| son 90 günlük görünüm | `window` · `radar.window_days` | `shared/radar/view.py` |
| haber araması | `python -m shared.radar find` · `Archive` (bir kez açılan arşiv) · `passage` (eşleşen yer) | `shared/radar/find.py`, `docs/RADAR_SEARCH.md` |
| özetin durumu | `summary_status`: `ready` / `pending` / `failed` / `none` | |
| metnin durumu | `text_status`: `full` / `cut` | |
| saklanan Türkçe cümle | `radar_translations` · `input_hash` | veritabanı adımı 22 |
| çeviri denemesi | `radar_translation_log` · `started` / `succeeded` / `failed` / `not_sent` / `interrupted` (koşu yarıda öldü) | iş adı `radar-translate` |
| alıcının teslim aldığı kayıtlar | `radar_deliveries` · `target` · `op`: `upsert` / `remove` | `shared/radar/changes.py` |
| Radar'ın AI harcama kaydı | `radar_ai_spend` · `reserved` (çağrı öncesi en kötü durum) / `settled` (düzeltme) | aylık tavan buradan denetlenir |
| tek koşu kilidi | `radar-translate.lock` | veritabanının yanında; aynı anda tek çeviri koşusu |
| Radar'ın AI sınırları | `radar.ai.monthly_max_usd` (tek aylık tavan) · `radar.translation`: `enabled` · `per_day_max` · `per_run_max` | `settings.yaml` |
| buluta gönderme | `python -m shared.radar sync` · iş adı `radar-sync` · kilit `radar-sync.lock` · `radar.sync.wait_for_eye_minutes`: zamanlanmış koşu süren taramayı en çok bu kadar bekler | `docs/RADAR_SYNC.md` |
| gönderme ayarları | `radar.sync`: `enabled` · `targets` · `max_batch_bytes` · `daily_write_limit` · `daily_request_limit` · `token_expires` | `settings.yaml`; sır `.env` içinde `RADAR_ACCESS_CLIENT_ID` / `RADAR_ACCESS_CLIENT_SECRET` |
| senkronu kapatan mesaj | `radar.sync.v1` · `sync_id` · `complete` · `health` | `shared/radar/contract.py` |
| bu veritabanının kimliği | `radar_source_id` | yerel `settings` tablosu |
| bulut veritabanının sürümü | `epoch` · teslim hedefi `dev:<epoch>` / `prod:<epoch>` | D1 `meta` |
| alıcı Worker | `radar-ingest` · D1 `radar-dev` / `radar-prod` (henüz kurulmadı) | `cloud/radar-ingest/` |

## Kod ve veritabanı adları (E1a haber zenginleştirme, 2026-12-27)

| Türkçe | Kodda | Nerede |
|---|---|---|
| yapılandırılmış çıkarım | `enrich` · `extract.v4` (eski yanıtlar `extract.v2` / `v3` okunur) · iş adı `radar-enrich` · kilit `radar-enrich.lock` | `docs/RADAR_EXTRACT_V4.md`, `shared/radar/enrich.py` |
| iddia (makaleden kanıtlı parça) | `claim` · `quote` · `verdict`: `accepted` / `flagged` / `rejected` | `radar_claims` (veritabanı adımı 23) |
| makalenin sorulma kaydı | `radar_enrichments` · `started` / `ok` / `failed` / `not_sent` / `interrupted` / `not_attempted` | veritabanı adımı 23 |
| olay (tek gerçek gelişme) | `event` · `event_id` · `relation`: `first` / `same_report` / `development` / `related` / `removed` | `radar_events`, `radar_event_claims` |
| etki (yön) | `impact` · `direction` · `basis`: `reported` / `observed` / `rule` / `hypothesis` · `via`: `supply` / `demand` / `inventory` · `status` · `confidence` | `shared/radar/impacts.py` (saklanmaz, okurken hesaplanır) |
| fiyatın ayrı sütunları (asla tek skora birleşmez) | `observed` / `supply_pressure` / `demand_pressure` / `inventory_pressure` / `forecast` / `hypothesis` · `price_signals` | `shared/radar/impacts.py` |
| sinyalin türü (yalnız `confirmed` sayılır) | `status`: `confirmed` / `unsupported` / `unlisted` / `unverified` / `hypothesis` / `planned` / `forecast` / `allegation` / `capacity` / `unconfirmed` | `shared/radar/impacts.py` |
| modelin işaret ettiği sözcük ve cümle | `canonical` · `mention` · `context_quote` · `development` · `reading`: `stated` / `inferred` · `cause_quote` | `extract.v3`, `shared/radar/mention.py` |
| değişen şey ve nasıl değiştiği | `measure` · `movement`: `rises` / `falls` / `unchanged` / `continues` / `resumes` / `stops` / `mixed` / `unknown` (`change` bundan türetilir) | `radar_claims` (veritabanı adımı 27) |
| değişimin sınırı (kapsam) | `product` · `product_relation`: `subtype` (alt ürün) / `input` (girdi) / `derivative` (türev) · `market` (pazar) · `compared_to` (kıyas dönemi) · `compared_words` (kıyası söyleyen kelimeler) · `scope` | veritabanı adımı 27, `shared/radar/impacts.py` |
| dışa aktarımda kapsam kodları | `flags` içinde `scope_subtype` / `scope_input` / `scope_derivative` · `scope_market_<bölge>` · `scope_vs_<kıyas>` | `shared/radar/export_v2/project.py` |
| adın iddiaya nasıl bağlandığı | `reference`: `explicit` (alıntıda adı geçiyor) / `coreference` (geri gönderen söz, `refers_by`) / `implicit` (yalnız anlaşılıyor) · reddedilince `reference_competing` / `reference_type` | `subjects` içinde, `shared/radar/mention.py` |
| ölçü kimin | `affects`: `own` (kendi ölçüsü) / `exposed` (yalnız mekanizmayla dolaylı) / `context` (sadece adı geçiyor) / `unclear` (model karar vermedi) | `subjects` içinde |
| alt ürün, girdi, türev sinyali (ana emtiaya taşınmaz) | `status`: `narrow` · tesis adı şirket adına karışmış: `company_includes_facility` | `shared/radar/impacts.py`, `shared/radar/entities.py` |
| ad kararım ve inceleme listesi | `radar_mappings`: `same` / `new` / `ignore` / `reset` · `enrich-map` · `enrich-report --review` | `shared/radar/mappings.py`, veritabanı adımı 25 |
| alıntının sözü iddiayla uyuşmuyor | `change_word_mismatch` · `change_negated` · `effect_change_mismatch` · `forecast_wording` · `allegation_wording` · `capacity_wording` | `shared/radar/wording.py` |
| İngilizce adın Türkçe karşılıkları | `aliases` | `shared/radar/aliases.py` |
| varlığın alıntıdaki dayanağı | `evidence`: `quote` / `context` / `topic` / yok · `entity_not_local` | `shared/radar/evidence.py` |
| kanıt olan ama olay açmayan açıklama | supporting statement · `supported` | `shared/radar/events.py` |
| saklı yanıtları bugünkü kurallarla yeniden işleme (model sorulmaz) | `enrich-replay` · `replay` | `shared/radar/replay.py` |
| hakkı düşmeyen arıza | `interrupted`: `infrastructure` / `batch_…` | `radar_enrichments.reason` |
| yapay zekâyı kim çalıştırır | `executor`: `none` / `codex` / `api` · `billing`: `paid` / `subscription` | `radar.enrich.executor`, `shared/radar/executor.py` |
| abonelik sınırı beklemesi | `radar_ai_pauses` · `resume_at` · `quota_wait_hours` | veritabanı adımı 23 |
| iş seçeneği | `models.extract` | `settings.yaml` |
| Codex (ChatGPT aboneliği) ile çalıştırma | `codex` · kapı `usage_confirmed` · `codex-check` | `radar.enrich.codex`, `docs/RADAR_CODEX.md` |
| sorulacaklar kuyruğu (adı verilen makaleler) | `radar_queue` | veritabanı adımı 24 |
| her çağrının tüketimi | `radar_executor_calls` | veritabanı adımı 24 |
| bir çalıştırmadaki model çağrısı sınırı | `max_calls_per_run` · `--max-calls` | `radar.enrich`, `shared/radar/calls.py` |

## Kod ve veritabanı adları (radar.v2 bağlantısı, 2026-12-28)

| Türkçe | Kodda | Nerede |
|---|---|---|
| zenginleştirmenin buluta gönderilmesi | `python -m shared.radar enrich-sync` · iş adı `radar-enrich-sync` · kilit `radar-enrich-sync.lock` | `docs/RADAR_EXPORT_V2.md` |
| gönderme anahtarları (ikisi de kapalı) | `radar.enrich_sync`: `enabled` (elle) · `after_sync` (haber eşitlemesinin ardından kendiliğinden) | `settings.yaml` |
| alıcının teslim aldığı `radar.v2` kayıtları | `radar_enrich_deliveries` · `kind`: `event` / `analysis` · `op`: `upsert` / `remove` | veritabanı adımı 26 |
| önce haber kuralı | bulutta son `radar.v1` eşitlemesi tamamlanmadan `radar.v2` gönderilmez | `shared/radar/export_v2/sync.py` |
