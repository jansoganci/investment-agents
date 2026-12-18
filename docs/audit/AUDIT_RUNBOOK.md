# Air denetim yürütme talimatı

Bu dosya yeni bir Cursor sohbetinin önceki konuşmaya ihtiyaç duymadan denetimi hazırlaması, başlatması, sürdürmesi ve kesintiden sonra devam ettirmesi içindir. Kapsam `AUDIT_PLAN.md` içindedir. Rapor `AUDIT_REPORT_TEMPLATE.md` iskeletinden üretilir ve Air’de kalır.

Denetim burada kendi kendine başlamaz. İlk mesaj yalnız hazırlık yapar. `BAŞLA` 11 aşamayı çalıştırır. `DEVAM` kaldığı yerden sürer.

## 0. Bu sohbetin kuralları

1. Makine MacBook Air olmalıdır. Üretim reposu `~/Downloads/investment-agents` yolundadır. Başka bir Mac’teysen dur ve bunu yaz.
2. Üretim koduna, mevcut testlere, `settings.yaml` dosyasına ve kural kartlarına yazma.
3. Üretim veritabanına ve gerçek kartlara yazma. Veritabanı normalde `~/investment-agents-data/investment-agents.sqlite` dosyasıdır. `.env` yolu değiştirmişse çalışan yolu kullan, değeri gösterme.
4. Yazma isteyen her test, denetim klasöründeki kopyada yapılır.
5. Ücretli AI çağrısı, yeni SEC veya Yahoo indirmesi, gerçek Telegram gönderimi ve canlı yayın ayrıca açık onay ister. Onay cümlesi yoksa bu yolları açma.
6. Gerçek portföy, kart metni, kişisel not, API anahtarı ve hassas sonuç GitHub’a gitmez. `commit`, `push`, `pull`, `merge` ve yayın yok.
7. Şirket için yeni hesaplama kuralı yazma. Mevcut kuralı doğrula.
8. `FAIL` kaydını değiştirme. Güvenli bağımsız kontrollere devam et.
9. Aynı sürüm ve aynı girdi için PASS olmuş testi tekrarlama.
10. Sohbet kesilirse çalışıyormuş gibi davranma. Yeni sohbet `DEVAM` ile aynı klasörden okur.

## 1. Hazırlık

İlk mesaj hazırlıktır. Test, derleme, yayın ve üretim yazımı yoktur.

1. `pwd` ve `hostname` ile Air’de olduğunu doğrula. Saat diliminin Istanbul olduğunu yaz.
2. `docs/audit/AUDIT_PLAN.md`, bu dosya ve `AUDIT_REPORT_TEMPLATE.md` dosyalarını oku. Planın sha256 değerini koşu kaydına yaz.
3. Üretim IA reposunda dal, tam HEAD ve `git status --porcelain` sonucunu yaz. Dosya değiştirme.
4. `git ls-remote` ile IA ve DD GitHub `main` SHA’larını oku. Üretim reposunu güncelleme.
5. DD okuyucusunun Air’deki yolunu bul. `site/agents/temel.js` içinde `kartDosyasi` ve `site/sirket.js` var mı bak. Yayın kopyası `~/investment-agents-data/decision-desk-publish` ise ona yazma ve dal değiştirme.
6. Python, uv, pytest ve Node sürümlerini yaz. Eksik aracı kurma.
7. Denetim klasörünü oluştur: `~/investment-agents-audits/<UTC-zaman>-<IA-kısa-SHA>/`. İçine `gecici/veri`, `gecici/drive`, `calisma`, `kanit` koy. Bunlar gerçek klasör olsun, Drive’a bağ olmasın.
8. Üretim veritabanını salt okunur aç. SQLite yedek komutuyla `gecici/veri/uretim-kopya.sqlite` dosyasını üret. Kopyada `PRAGMA integrity_check`, `PRAGMA foreign_key_check` ve `PRAGMA user_version` çalıştır. Tablo sayılarını salt okunur üretim sayımıyla karşılaştır. Üretim dosyasının boyutu kopyadan sonra aynı kalmalı.
9. Gerçek kart klasörünün yolunu Drive kökünden bul. Klasörü açabilir misin, yalnız bunu dene. Dosya içeriğini hazırlık raporuna kopyalama.
10. `ILERLEME.md` dosyasına makine, iki SHA, plan hash’i, kopya bütünlüğü ve hazırlık sonucunu yaz.

Hazırlık sonucu üç değerden biridir.

- **HAZIR:** Air doğrulandı, iki SHA okundu, DB kopyası bütün, rapor klasörü yazılabilir.
- **KISITLI HAZIR:** kopya ve kod var, Hermes günlüğü, tarayıcı veya canlı site eksik. Eksik kontrolleri yaz.
- **HAZIR DEĞİL:** Air değilsin, DB kopyası alınamıyor veya rapor klasörü yazılamıyor.

Sonra dur. `BAŞLA` bekle.

## 2. BAŞLA

Kullanıcı `BAŞLA` dediğinde:

1. Hazırlık kaydını ve plan hash’ini tekrar oku. Klasör, SHA ve DB kopyası aynı değilse dur.
2. `AUDIT_REPORT_TEMPLATE.md` iskeletini denetim klasöründeki `AUDIT_REPORT.md` dosyasına kopyala. Git reposuna koyma.
3. Aşama 01’den 11’e kadar sırayla ilerle.
4. Her aşamanın sonunda o aşamanın tablo satırını ve kanıt bölümünü yaz. Dosyayı hemen yeniden oku. `ILERLEME.md` içine son biten kimliği ve sonraki kimliği yaz.
5. Kullanıcı onayı bekleme.
6. `FAIL` ve `BLOCKED` sonuçlarını olduğu gibi bırak. Aynı aşamadaki ve sonraki aşamalardaki güvenli bağımsız kontrolleri çalıştır.
7. Üretim yazma riski veya gizli veri sızıntısı görürsen yalnız o yolu kes, olayı kaydet, diğer güvenli kontrollere devam et. İzolasyon tamamen bozulursa dur.
8. Bitince tek raporu kapat. Sohbete en çok 10 satırlık Türkçe özet yaz: biten aşama sayısı, yerel karar, canlı karar, en önemli üç bulgu, sıradaki küçük adım.

Test komutları denetim klasöründeki geçici kopyadan yürür. `DATA_DIR` ve `DRIVE_DIR` bu klasörü gösterir. `DECISION_DESK_DIR` doğrulanmış DD kökünü gösterir. Üretim `.env` dosyasını komut satırına basma.

Mevcut pytest ve Node testleri bir kez toplanır ve bir kez çalışır. Sonuçlar ilgili kimliklere bağlanır. Aynı paket ikinci kez çalıştırılmaz. Eksik kanıt için yazılan geçici betik `calisma/` altında kalır.

## 3. Aşama sırası

Sırayı bozma. Bir üst aşama FAIL olsa bile sonraki aşama kendi bağımsız örneğiyle sınanabilir. Gerçek zincir kopuksa 11-A bunu açık bırakır.

| Sıra | Aşama | Bitince rapora yazılacak |
|---|---|---|
| 1 | 01-A, 01-B, 01-C, 01-D | Envanter, sürüm farkı |
| 2 | 02-A … 02-F, 02-D1 | Seçilen kaynak ve uyarı |
| 3 | 03-A … 03-F, 03-K01 … 03-K23 | 23 satırın tamamı |
| 4 | 04-A … 04-D1 | Sınıf ve karar eşikleri |
| 5 | 05-A, 05-B, 05-C ve on Buffett kimliği | Tez, soru, cevap durağı |
| 6 | 06-A … 06-D | Sahte model ve kısmi denetim |
| 7 | 07-A … 07-H | Kopya bütünlüğü ve kart eşlemesi |
| 8 | 08-A … 08-K, J01 … J09 | Komut, iş ve Telegram izi |
| 9 | 09-A … 09-F | Aktarım ve mahremiyet |
| 10 | 10-A … 10-F | Yerel tarayıcı, iki genişlik |
| 11 | 11-A … 11-E | Zincir, canlı açıklar, BLOCKED yeniden bakış |

07-G kopyası hazırlıkta alındıysa aşama 07 onu kullanır, yeniden kopyalamaz. Kopyanın üretimden sonra değişmediğini boyutu ve bütünlük sonucuyla doğrular.

## 4. DEVAM

Yeni sohbette kullanıcı `DEVAM` derse:

1. Aynı `~/investment-agents-audits/` klasöründeki `AUDIT_REPORT.md` ve `ILERLEME.md` dosyalarını oku.
2. Plan hash’ini, IA SHA’sını, DD SHA’sını ve DB kopyasının bütünlük satırını doğrula.
3. Bunlardan biri değişmişse eski sonucu yeni sürüme mal etme. Değişen kimlikleri geçersiz say ve yalnız onları yeniden çalıştır.
4. İlk eksik veya geçersiz kontrolden 11-E sonuna kadar ilerle.
5. PASS duran ve hâlâ geçerli kontrolleri tekrarlama.
6. Raporu aynı dosyada güncelle. İkinci rapor açma.

`ILERLEME.md` yoksa veya rapor ile kayıt çelişiyorsa tahmin etme. Çelişen kimliği yaz ve kullanıcıya tek soru sor: hangi klasör koşunun klasörü.

## 5. Yazılmayacak yerler

- `~/Downloads/investment-agents` içindeki izlenen dosyalar.
- `~/investment-agents-data/investment-agents.sqlite` ve `decision-desk-publish`.
- Drive altındaki `Investing/Stocks/` kartları ve `Investing/Export/` dosyaları. Bunlar salt okunur.
- `.env`, Hermes ayarı, Telegram bot ayarı.
- GitHub, bu denetimin raporu için.

Kalıcı rapor yalnız `~/investment-agents-audits/<koşu>/AUDIT_REPORT.md` dosyasıdır. Kanıt dosyaları aynı klasörde `kanit/` altına, hassas metin olmadan konur.

## 6. Hazır başlangıç mesajı

Air’de yeni sohbete ilk mesaj olarak `AUDIT_RUNBOOK.md` sonundaki hazır metin yapıştırılır. O metin hazırlık yapar ve durur. Hazırlık sonucu görüldükten sonra ikinci mesaj `BAŞLA` olur. Kesinti sonrası mesaj `DEVAM` olur.

```text
MacBook Air üzerindeki yatırım ajanları denetimini hazırla.
Önceki sohbete ihtiyaç duyma.
~/Downloads/investment-agents/docs/audit/AUDIT_RUNBOOK.md dosyasını oku ve uygula.
AUDIT_PLAN.md ve AUDIT_REPORT_TEMPLATE.md dosyalarını da oku.
Yalnız hazırlık yap.
Üretim veritabanına, gerçek kartlara ve üretim koduna yazma.
Test, derleme, yayın, pull ve ücretli çağrı başlatma.
Hazırlık tablosunu doldur.
HAZIR, KISITLI HAZIR veya HAZIR DEĞİL de ve dur.
BAŞLA komutumu bekle.
```
