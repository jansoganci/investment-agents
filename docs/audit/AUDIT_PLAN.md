# Yatırım ajanları ve Decision Desk | Uçtan uca denetim planı

**Sürüm 1.1 · 18 Aralık 2026 · Yürütme MacBook Air’e alındı**

Bu dosya 1.0 adayının kapsamını korur. 11 aşama, 59 kontrol grubu, 23 KPI, 10 Buffett kimliği, 9 zamanlanmış iş ve ilk görüşteki 10 konu duruyor. Air’de gerçek sisteme bakmak için 8 kontrol eklendi. Yürütme talimatı `docs/audit/AUDIT_RUNBOOK.md` içindedir. Rapor iskeleti `docs/audit/AUDIT_REPORT_TEMPLATE.md` içindedir.

**Ana soru**  
Bir şirket hakkında hangi sorular soruldu, hangi yanıtlar üretildi, hangi sayılar doğru hesaplandı, hangileri kaydedildi ve kullanıcı bunları nerede görebiliyor? Her özellik için ilk kopan noktayı kanıtla. Kullanıcının göremediği bir sonuç için tek başına “kodda var” yeterli cevap sayılmaz.

**Kapsam**  
[jansoganci/investment-agents](https://github.com/jansoganci/investment-agents) (IA), [jansoganci/decision-desk](https://github.com/jansoganci/decision-desk) (DD), Air’deki çalışan kopyalar, izole edilmiş üretim veritabanı kopyası, gerçek kartların salt okunur karşılaştırması ve erişilebilen yerel kanıtlar. Hermes, Telegram, zamanlanmış işler ve `karar.truecost.lol` ayrı doğrulama noktalarıdır. Bu dosya kendi başına arka plan görevi başlatmaz.

## 0. Bu sürümde değişen yürütme kararı

Denetimin tamamı MacBook Air üzerinde yapılır. Gerçek veritabanı, şirket kartları, Hermes ve çalışan sistem oradadır. Geliştirme Mac’indeki çalışma klasörleri ve 18 Aralık hazırlık kopyası bu koşunun kaynağı değildir.

18 Aralık hazırlığında okunan referanslar yalnız sürüm karşılaştırması içindir: IA `8d39d586c824f34b680f9626a6c33f74631a70bc` ilk görüş, IA `9836195ed7180431f474de422761ccb4c019fe78` ve DD `32b669583c3a8208c94ea57076a774ae9e2b7a4e` o günkü GitHub `main`. Air koşusu kendi SHA’larını yeniden okur. Air’de çalışan kod ile GitHub `main` farklıysa 01-D bunu kaydeder. Denetim sırasında üretim reposunda `pull`, `reset`, `merge` veya yayın yapılmaz.

Yeni kontroller:

| Kimlik | Eklenen kontrol |
|---|---|
| 01-D | Air’de çalışan IA ve DD kodunun GitHub `main` ile uyumu |
| 03-F | Kayıtlı KPI hesapları ve eksik değerler, izole veritabanı kopyasında |
| 05-C | Geçmiş analizler, yatırım tezleri, sorular ve cevaplar |
| 07-G | Üretim veritabanının tutarlı ve izole kopyasında veri doğruluğu |
| 07-H | Gerçek şirket kartları ile SQLite kayıtlarının tutarlılığı |
| 08-K | Hermes komutları, zamanlanmış görevler ve Telegram kanıtı |
| 09-F | Gerçek export dosyaları ile Decision Desk’e aktarılan verilerin tutarlılığı |
| 11-E | Daha önce erişilemediği için BLOCKED kalabilecek kontrollerin Air’de yeniden değerlendirilmesi |

## 1. Korunan kapsam

Aşağıdaki 59 kimlik eksiltilemez. Alt sonuçlar aynı kimliğe bağlanır. Test adı kodda değişmişse yeni karşılığı yazılır, kontrol silinmez.

| Aşama | Korunan kimlikler |
|---|---|
| 01 | 01-A, 01-B, 01-C |
| 02 | 02-A, 02-B, 02-C, 02-D, 02-D1, 02-E, 02-F |
| 03 | 03-A, 03-B, 03-C, 03-D, 03-E ve 03-K01 … 03-K23 |
| 04 | 04-A, 04-B, 04-B1, 04-C, 04-D, 04-D1 |
| 05 | 05-A, 05-B ve 05-B1, 05-B2, 05-A4, 05-A1, 05-C1, 05-D3, 05-E3, 05-E1, 05-F1, 05-F2 |
| 06 | 06-A, 06-B, 06-C, 06-D |
| 07 | 07-A, 07-B, 07-C, 07-D, 07-E, 07-F |
| 08 | 08-A, 08-B, 08-C, 08-D, 08-E, 08-F, 08-G, 08-H, 08-I, 08-J ve J01 … J09 |
| 09 | 09-A, 09-B, 09-C, 09-D, 09-E |
| 10 | 10-A, 10-B, 10-C, 10-C1, 10-D, 10-E, 10-F |
| 11 | 11-A, 11-B, 11-C, 11-D |

İlk görüşteki on konu da duruyor: 08-F arama, 08-G sabah bülteni, 09-A ve 09-D aday ve kart şemaları, 09-E yayın taklidi, 05-D3 ve 08-H açık kalemler ve `keep`, 07-D ve 07-E portföy, alarm ve tekrar işlem, 02-D ve 04-D Eye, Counter ve Research, 04-B ve 10-D kurum, panel, makro ve tema, 02-F ve 06-D finansman iştiraki ve borç, 08-I Hermes isim çakışmaları.

05-B grup adı ile 05-B1 vaka kimliği karıştırılmaz. KPI kimlikleri 03-K01 … 03-K23 olarak ayrı kalır.

### Bilinçli kapsam sınırı

İncelenen sürümde çalışır hale gelmemiş PDF okuyucu, işletme sermayesi taslağı, öneri aşamasındaki 90 günlük haber filtresi ve piyasa değeri bandı, yol haritası §10.5 fikirleri, onaylanmayan Berkshire maddeleri (E4 dahil), bağımsız yönetim güveni sorusu ve eski kartların toplu yeniden analizi bu koşuda geliştirme talebi değildir. Exxon CIK ayrımı bilinen açık olarak izlenir. Varsa yanlış veri etkisi kaydedilir, yeni çözüm zorunlu özellik sayılmaz. Sektör filtresi, “Nasıl okunur” ve karşılaştırma seçimini bağlantıda saklama ertelenmiş işlerdir. Kapsam dışı satırlara N/A ve gerekçesi yazılır. Güncel sürümde bunlardan biri artık uygulanıyorsa 01’de kanıtı gösterilir ve ilgili teste alınır. Şirket bazlı yeni hesaplama kuralı yazılmaz.

## 2. Air üzerinde yürütme

Yeni sohbet `AUDIT_RUNBOOK.md` ile hazırlanır. Kullanıcı `BAŞLA` deyince 01–11 sırayla, her aşamadan sonra yerel rapor güncellenerek ve arada onay beklenmeden yürür. `FAIL` kaydedilir, güvenli bağımsız kontrollere devam edilir. `DEVAM` ilk eksik ve hâlâ geçerli kontrolden sürer. Tamamlanmış ve geçerli test tekrarlanmaz.

### Hazırlık tablosu

| Kontrol | Kaydedilecek kanıt | Hazır olma şartı |
|---|---|---|
| Makine | Bu oturumun Air olduğu, üretim klasörü ve saat dilimi | Istanbul saati, üretim reposu doğrulandı |
| IA ve DD | Air HEAD, dal, temiz veya kirli durum, GitHub `main` tam SHA | 01-D için iki taraf da okundu, üretim güncellenmedi |
| Köprü | DD okuyucusunun yolu, `site/agents/temel.js`, `site/sirket.js`, ilgili Node testleri | Doğru sürümün dosyaları mevcut |
| Çalıştırıcılar | Python, uv, pytest, Node, yerel tarayıcı | Sürümler yazılı, eksikler açık |
| Veri | İzole DB kopyasının bütünlük sonucu, paket örnekler, gerçek export’un salt okunur yolu | Hangi örneğin hangi kanıt düzeyine yettiği biliniyor |
| İzolasyon | Denetim klasörü, geçici DB, geçici Drive, üretim yollarının ayrımı | Yazma testleri yalnız kopyada |
| Etki | Air SHA’sı GitHub `main` veya 18 Aralık referansından farklıysa değişen kurallar | Sessiz sürüm değişikliği yok |

**HAZIR:** iki kaynak okunmuş, izole DB kopyası alınmış, rapor klasörü yazılabilir, üretim yolları yazma testinden ayrı. Bu ifade canlı kabul anlamı taşımaz. **KISITLI HAZIR:** en az bir anlamlı kontrol güvenle yapılabilir, eksikler listelenir. **HAZIR DEĞİL:** üretimden güvenli kopya alınamıyor veya rapor Air’de kalıcı yazılamıyor. Air’de Hermes günlüğü veya canlı site eksik diye yerel ve kopya testleri durmaz.

## 3. Güvenlik ve çalışma sınırları

- Üretim veritabanına ve gerçek kartlara yazma. Üretim dosyası `~/investment-agents-data/investment-agents.sqlite` yolundadır. `.env` bu yolu değiştirmişse çalışan yolu kullan, değeri rapora ve sohbete yazma.
- Yazma, taşıma, yükseltme ve tekrar deneme yalnız denetim klasöründeki kopyalarda yapılır. Üretim kopyası önce SQLite yedek komutuyla alınır. Kaynak bağlantı salt okunur açılır.
- Üretim kodunu, `settings.yaml`, kural kartlarını ve mevcut testleri değiştirme. Geçici bağımsız test ve hesap betiği yalnız denetim klasöründe durur. Bunlar Git’e girmez.
- Ücretli model çağrısı, yeni SEC veya Yahoo indirmesi, gerçek Telegram gönderimi ve canlı yayın için ayrıca açık kullanıcı onayı gerekir. Onay yoksa sahte model, kayıtlı girdi ve gönderim taklidi kullanılır.
- Gerçek portföy bilgileri, veritabanı kopyası, kart içerikleri, kişisel notlar, API anahtarları ve hassas denetim sonuçları GitHub’a gönderilmez. Gerçek rapor Air’de kalır: `~/investment-agents-audits/<koşu>/AUDIT_REPORT.md`.
- Sohbet özeti ticker, alan adı, sonuç ve kanıt kimliği taşıyabilir. Not metni, işlem fiyatı, adet, maliyet ve anahtar taşımaz.
- `DATA_DIR`, `DRIVE_DIR` ve `DECISION_DESK_DIR` test sürecinde denetim klasörünü gösterir. Gerçek yolu işaret eden sembolik bağ reddedilir.
- Yayın kopyası `~/investment-agents-data/decision-desk-publish` salt okunur incelenir. `python -m shared.export --publish` çalıştırılmaz. Uzak uca `commit` veya `push` yapılmaz.
- Hermes iş tanımları okunur, değiştirilmez. Canlı zamanlayıcı bu denetim tarafından başlatılmaz.
- Mevcut depolarda dosya, indeks, dal veya Git ayarı değiştirme. Kimlik bilgisi yöneticisini kapatma. Gizli değerleri ekrana basma.

## 4. Kanıt standardı

Her testin kimliği sabittir. Her testte girdi, referansın kaynağı, beklenen, gözlenen, fark, komut veya yol, kanıt dosyası ve sonuç kaydedilir. Yeni bulunan özellik en yakın aşamaya bağlanır. Gereklilik belirsizse karar ihtiyacı kaydedilir, ürün kararı verilmez.

| Sonuç | Ne zaman kullanılır? |
|---|---|
| PASS | Kontrol gerçekten çalıştı ve kabul şartının tamamını karşılayan kanıt var |
| FAIL | Gözlenen davranış açık bir gerekliliğe aykırı. Önceden var olan hata da FAIL olur |
| PARTIAL | Gerekli kanıtın yalnız bir bölümü elde edildi. Kanıtlı hata varsa onu ayrıca FAIL kaydet |
| BLOCKED | Erişim, girdi, bağımlılık veya izin eksikliği nedeniyle kontrol çalıştırılamadı |
| N/A | Bu durum için iş kuralı uygulanmıyor. Gerekçe zorunlu |

Bir oranın geçerli nedenle boş kalması testi PASS yapabilir. Test edilemeyen özellik N/A olamaz. Doküman incelemesi, çalışan kod, bağımsız doğrulama, kullanıcıya ulaşma ve canlı doğrulama ayrı kanıtlardır. Her kanıt **statik / sentetik / kayıtlı gerçek veri / kullanıcıdan gelen canlı kanıt / doğrudan canlı** olarak etiketlenir. Yerel tarayıcı testi canlı siteyi, komut çıktısı Telegram teslimini kanıtlamaz.

Kanıt düzeyleri:

| Düzey | Ne kanıtlar | Ne kanıtlamaz |
|---|---|---|
| Paketli `tests/fixtures/sec` ve `filings` | Kayıtlı ham girdiyle seçim ve hesap | Air’deki güncel şirketin bugünkü sonucu |
| Sentetik kopya | Yazma, tekrar, sınır ve mahremiyet | Gerçek bir şirketin kayıtlı sayısı |
| İzole üretim kopyası | Air’de saklanan kayıt, kart başlığı, soru ve export kaynağı | Canlı sitede yüklenen dosya |
| Gerçek export ve yayın kopyası, salt okunur | Aktarılan JSON’un kendi içindeki eşitlik | `karar.truecost.lol` ekranı |
| Hermes günlüğü ve iş tanımı | Tanımlı komut ve kayıtlı teslim izi | Yeni bir mesajın şu an gittiği |
| Doğrudan canlı site | Giriş sonrası görünen veri | Kodun yerelde hesapladığı değer |

Verimli çalışma kuralları 1.0 adayındaki gibi durur. Mevcut güvenli testler bir kez çalışır ve aşamalara bağlanır. Aynı veri ve sürüm için tek çıktı birden çok aşamada kullanılır. 80 şirket yeniden analiz edilmez. Ek test yalnız eksik kanıt için, denetim klasöründe yazılır. Geçici ortam hatasında güvenli tek tekrar yeterlidir. Gizlilik veya canlı yazma riski varsa etkilenen yol kesilir. İzolasyonun bütünü bozulursa dur ve olayı kaydet.

Mevcut testleri bir kez çalıştırmadan önce, yalnız bu koşu için `DECISION_DESK_DIR` doğrulanmış DD kökünü göstermelidir. Değişken yokken Python testi geçebilir. Node adımı kanıtlanamazsa 09-A köprüsü PASS olamaz. Kurulu olmayan paket ağdan otomatik çekilmez. Önceki PR kanıtı yalnız aynı kaynak, test, girdi ve ortam doğrulanırsa kullanılır.

Hedefli şirket örnekleri durur. MU yıllık ana örnek, NVDA veya MSFT son 12 ay örneği. MCD, GE, KO, BA ve RIVN için yalnız ilgili küçük regresyon girdileri. Bütün kartlarda ucuz şema ve kapsam taraması yapılabilir. Paketli SEC örnekleri: BA, DOW, GE, INTC, JPM, KO, NKE, NVDA, NVO, PFE, PLTR, RIVN, SBUX, SNAP. Dosya örnekleri: GE ve NVDA 10-Q. MCD için paketli ham dosya yoksa kayıtlı kurgu regresyon kullanılır. MU ham dosyası pakette yoksa gerçek MU iddiası izole kopyadaki kayıtlı girdiyle sınırlanır.

## 5. On bir aşama

### 01 | Geliştirme envanteri ve izlenebilirlik

**01-A** Her iki depoda karar → kod → çağıran giriş → test → kullanıcı çıktısı ilişkisini çıkar. Son değişikliklerle sınırlı kalma. Aktif komut listesini kayıtlı uygulayıcılarla, zamanlanmış işleri çalıştırılan modüllerle, site menüsünü gerçek rotalarla karşılaştır. PR numarasını tek başına tamamlanma kanıtı sayma.

**01-B** IA tarafında Eye, Counter, Research, Analysis, Portfolio, bülten, denetçi, komutlar, veri kaynakları, depolama ve aktarımı ara. DD tarafında kurum raporu girişi, doğrulama, hisse, makro, tema, rapor akışı, Ajan takip ve karşılaştırmayı tara. Araştırma dahil her modülün hangi parçasının gerçekten kurulu olduğunu göster. Devre dışı, çalışmayan, yalnız belgede geçen ve yalnız testte bulunan kodu ayır.

**01-C** Raporun başına özelliğin tetikleyicisini, hesap veya cevabı, veritabanı ve kartı, komutu, Telegram’ı, export’u, web ve mobili, ilk kopmayı ve test kimliğini yazan matrisi kur. Bilinçli gizlilik sınırını görünürlük hatası sayma. Bir özellik ilk kez ileride fark edilirse matrise ekle ve eksik kontrolü çalışma bitmeden tamamla.

**01-D** Air üretim reposunun dalını, tam HEAD’ini ve çalışma ağacı durumunu yaz. GitHub `main` tam SHA’sını `git ls-remote` ile oku. DD için Air’de bulunan okuyucu kopyası ile GitHub `main` SHA’sını ayrıca yaz. Yayın kopyasının SHA’sını salt okunur kaydet. Fark varsa değişen kuralları ve bağlı testleri say. Üretim reposunu bu kontrol sırasında güncelleme. Kirli ağaç veya eski SHA bir sonuçtur, sessiz düzeltme değildir.

**Kabul** Her etkin özellik bir teste bağlı. Plansız eklemeler, uygulanmamış kararlar, kapsam dışı işler ve sürüm çelişkileri gerekçeli. Gerçek envanter olmadan “tümü kapsandı” yazma.

### 02 | Kaynaktan doğru verinin seçilmesi

**02-A** `shared/sec`, `shared/prices` ve ilgili kaynak okuyucularını incele. Kaydedilmiş ham veride şirket kimliği, para birimi, ölçek, rapor türü, etiket, erişim numarası, dönem, bildirim tarihi ve konsolide kapsamı izleyerek bağımsız satır seç. Aynı döneme ait düzeltme, DEF 14A, akış ve bilanço, kümülatif ara dönem ve tek çeyrek karışmasın. 52/53 hafta, 29 Şubat, eksik yıl ve en güncel tamamlanmış mali yılı sına. Yıl sonu tahminini gerçekleşme diye kullanma.

**02-B** MU borç vakasında 2,792 milyar ve yaklaşık 5,18 milyar USD adaylarını önceki inceleme ipuçları olarak ele al. Sabit faizli alt kalem, toplam borç, vade, kira kapsamı ve mükerrer toplama olasılığını aynı rapordaki bağlamlarla uzlaştır. Büyük olanı kendiliğinden doğru kabul etme. Belge yoksa kesin tutar BLOCKED kalır. İki adayla hangi alanların değiştiğini ayrı duyarlılık hesabıyla göster. Net nakit durumunun korunması borç seçimini doğrulamaz.

**02-C** Yahoo kapanış, temettü ve bölünmede olay tarihinin borsa saat dilimini kullan. GE için 4 Ocak 2023 ve 2 Nisan 2024 ayrışmalarını, 2021 ters bölünmesini, yaz/kış geçişini, saat dilimi olmayan eski kaydı ve geçersiz bölgeyi sına. Olayın tarihi değişirken tutar değişmesin. FRED, kur, enflasyon ve diğer etkin kaynaklarda eski, eksik veya hatalı yanıtı da dene. Yeni indirme yapma. Air’de zaten duran kayıtlı yanıt kullanılabilir.

**02-D** Eye ve Counter için kayıtlı veya kurgu içerikte aynı yazının tekrarı, bir yazıda tekrarlanan şirket, yanlış etiket, kaynak filtresi, hafta sınırı, ilk kez görülen şirket, önceki hafta, eksik hafta ve hiç çalışmamış görev senaryolarını karşılaştır. Kaynak metni rapora alma.

**02-D1** Sahte içerikten şirket, fon ve benzer isimli iki şirketi ayır. Tekrarlanan adların tek yazı sayılmasını, yeni etiketin doğru biçimde beklemeye düşmesini, kapalı kaynak filtresini ve art arda kesilen sayfalardaki oturum uyarısını güncel kuralla test et. Gerçek çerez veya giriş bağlantısı kullanma. Counter’da ayarlar 3 ve 6 ise 2/3/5/6 ayrı yazı için 0/1/1/2 puan bekle. Eşikler değişmişse kayıtlı kurala göre sınırları yenile. Bunlar zorunlu çevrimdışı testlerdir.

**02-E** DD tarafında kurum raporunun işlenme yolunu güncel kurallardan çıkar. Örnek kurum raporu, gerçekleşme ve tahmini ayıran kaynak satırları, tek raporda iki şirket, aynı raporun tekrarı, aynı gün iki kurum, uzun rapor, geçmiş ve akış tutarlılığını sına. Geçersiz paketin reddini, eşzamanlı iş ve geri alma davranışını yalnız test kopyasında veya kayıtlı olaylarla değerlendir. Harici rapor işleyicisi, Drive ve takip tablosunun görmediğin kısmını ayrı yaz. Gerçek dosya taşıma veya `git revert` çalıştırma.

**02-F** Kısa vadeli borcu toplam borcun zaten kapsadığı ve ayrı eklenmesi gereken iki ham SEC örneği hazırla. Her kalemin hangi kapsamda bir kez sayıldığını göster. `shared/sec/facts.py` içindeki gerçek seçim yolunu test et. `figurecheck.py` teşhis içindir. Onu bağımsız doğruluk ölçütü olarak kullanma. `finance_arm` listesindeki ve dışındaki iki kurgu şirketin aynı girdisini karşılaştır. Uyarı ilgili şirkette görünmeli, borç yeniden hesaplanmamalı.

**Kabul** Her seçilen örnek ham kayda kadar izlenebilir. Eksik kaynak, yanlış seçim ve uyarı üreten çelişki ayrı sonuçlanır.

### 03 | 23 gösterge ve diğer finansal hesaplar

**03-A** `agents/analysis/comparison.py`, `measures.py`, `shared/sec` ve değerleme üreticisini incele. Beklenen sonucu hesaplayan betik üretim hesaplayıcısını, onun seçtiği ara değerleri veya web çıktısını referans olarak kullanamaz. Ham girdiyi ayrı seç, dönemleri bağımsız kur, sonra uygulamayı çalıştır. Yalnız yayımlanmış JSON varsa aktarım eşitliği sınanabilir, ham finansal doğruluk açık kalır.

**03-B** Aşağıdaki her numaraya bir sonuç satırı aç. Her geçerli tarih ve büyüme penceresini ayrıca kontrol et. En az bir sayısal veya kategorik olumlu örnek ve bir sınır durumu kullan. Para, oran, kat ve yıl birimlerini göster. FCF burada **faaliyet nakdi − yatırım harcaması − hisse bazlı ödeme** anlamındadır. TTM son 12 ay, FY tamamlanmış mali yıldır. Seri, mevcut son beş FY ve varsa ayrı TTM satırıdır.

| Kimlik | Gösterge | Bağımsız referans ve sınır |
|---|---|---|
| 03-K01 | Gelir büyümesi | Eş dönemlerde 1, 3, 5 yıl. Başlangıç pozitif olmalı. |
| 03-K02 | Brüt kâr büyümesi | Aynı pencereler. Negatif başlangıçtan pozitif büyüme türetme. |
| 03-K03 | Hisse başına kâr büyümesi | Aynı pencereler. Adi hissedara ait seyreltilmiş kâr ve pay ölçeğini mutabık kıl. |
| 03-K04 | Hisse başına FCF büyümesi | FCF / karşılaştırılabilir ağırlıklı hisse. Eksik CapEx veya ödeme sıfır olamaz. |
| 03-K05 | Brüt kâr marjı | Brüt kâr / gelir, seri. |
| 03-K06 | Faaliyet kâr marjı | Faaliyet kârı / gelir, seri. |
| 03-K07 | Net kâr marjı | Net kâr / gelir, seri. F/K için seçilen payı buraya taşımama. |
| 03-K08 | Nakit dönüşümü | Üç tam FY toplam FCF / toplam net kâr. TTM oranı ayrı. İki yıl yetmez. |
| 03-K09 | FCF marjı | FCF / gelir, seri. Negatif sonuç korunur. |
| 03-K10 | Yatırım harcaması / faaliyet nakdi | Seri. Harcama işareti ve geçersiz paydayı sına. |
| 03-K11 | Net borç / ortalama FCF | Son borç eksi likit varlıklar, üç tam FY ortalama FCF’ye bölünür. Net nakit, negatif FCF, sıfır ve eksik ayrılır. |
| 03-K12 | Faiz karşılama | Faaliyet kârı / faiz gideri, seri. Sıfır faiz sonsuz kat gösterilmez. |
| 03-K13 | Cari oran | Aynı bilanço tarihinde dönen varlık / kısa vadeli yükümlülük. Akış gibi toplama. |
| 03-K14 | Vergi sonrası sermaye getirisi | Vergi sonrası faaliyet kârı / (varlıklar − kısa vadeli yükümlülükler − likit varlıklar), seri. |
| 03-K15 | Maddi sermaye getirisi | 03-K14’ün paydası ayrıca şerefiye ve diğer maddi olmayan varlıklardan arındırılır. Çift düşüm ve negatif paydayı sına. |
| 03-K16 | Hisse sayısı değişimi | 1, 3, 5 yılda son / ilk − 1. Toplam değişim. |
| 03-K17 | Temettü / FCF | Seri. Doğrulanmış sıfır temettü, eksik veri ve pozitif olmayan FCF ayrılır. |
| 03-K18 | Hisse bazlı ödeme / gelir | Seri. Eksik ödemeyi sıfır kabul etme. |
| 03-K19 | Rekabet avantajı | Tür, kanıt durumu ve değerlendirme tarihi. Metin ve kaynak incelemesi 05’te. |
| 03-K20 | F/K | Aynı tarihli piyasa değeri / pozitif adi hissedar kârı. İmtiyazlı temettüyü iki kez düşme. |
| 03-K21 | PEG | F/K / geçerli büyümenin yüzde puanı. %25 tavan, mevcut değerleme tarih aralığı, geçersiz büyüme. |
| 03-K22 | Güncel FCF getirisi | Son uygun FCF / tarihli piyasa değeri. |
| 03-K23 | Ortalama FCF getirisi | Onaylı gözlem penceresinde ortalama FCF / aynı piyasa değeri. En az iki uygun gözlem ve eksik yıl kuralını doğrula. |

**Karar önceliği (03-K20 ve 03-K23)** IA’nın 16 Aralık tarihli adi hissedar kârı kararı F/K paydasını belirler. DD karar belgesinde “pozitif net kâr” ifadesi kaldıysa belge uyumsuzluğu yaz. Uygulama hatasını yalnız fiili hesap tersini yapıyorsa kaydet. İki kârın farklı olduğu örnek kullan. Ortalama FCF getirisini en az iki uygun gözlemle dene. Gerçek gözlem penceresini bilmeden “üç tam yıl” etiketi verme. 03-K10 faaliyet nakdini, 05-A4 geliri payda alır.

**03-C** 03-K01 … 03-K04 için (son / ilk)^(1/n) − 1 kullan. Negatif son, sıfır son, negatif veya sıfır başlangıç, kopuk dönem ve eksik girdiyi ayrı sına. TTM akışlarını FY + cari ara dönem − önceki eş ara dönem olarak kur. TTM EPS için aynı ölçekteki gün ağırlıklı seyreltilmiş payları ve uygun kârı kullan. Üç EPS’yi doğrudan toplama. 03-K14 ve 03-K15 için vergi öncesi kâr, vergi, %0–35 sınırı, zarar durumundaki %21 kuralı, eş kapsamlı kâr + vergi alternatifi ve eksik konsolide kalemleri sına.

**03-D** Yuvarlama sınırını sonuçları görmeden belirle. Tam girdilerde yalnız kayan nokta toleransı kullan. Raporlanmış milyon birimlerde kaynağın hassasiyetinden aralık üret. Sayı, işaret, birim, dönem ve kategori uyuşmasını ayrı denetle. Ekran gösterimi için ham oranı yalnız bir kez yüzdeye çevirip tanımlı basamakta karşılaştır. Yakın duran yanlış dönemi geçirme.

**03-E** Hedefli regresyonlar

- NVDA 10’a 1, sentetik 3’e 2 için 25/15, kesirli ve ters bölünme, ardışık olaylar, ikinci kez ölçekleme, doğrulanmamış sıçrama. Tarihsel CapEx eksikse beş yıllık FCF büyümesini doldurma.
- MCD milyon birimi, yuvarlanmış DEF 14A etkisi, eski yedi hisse kaydı, PEG, borç süresi ve iki sermaye getirisi. GE ayrışmaları sonrası 1/3/5 yıllık değişim ve konsolide veri eksikliği. KO yuvarlama, BA adi hissedar kârı ve PEG. RIVN manuel borç uyarısındaki eski test sorununu atlama.
- MU FY2026 kayıtlı örneğinde 3 yıllık büyümelerin bazıları, PEG ve ayrı TTM satırı boş olabilir. Negatif taban nedenini ancak ham kayıt destekliyorsa doğrula. MSFT veya eşdeğer bir örnekte TTM ve FY aynı anda kalsın. Banka, sigorta ve GYO için geçerli kapsam dışı davranışı sına.
- Önceki rakamları yalnız aynı veri hash’i ve aynı tarihler için regresyon karşılaştırmasında kullan. Eski sonuca uymak bağımsız hesap yerine geçmez.

**03-F** İzole üretim kopyasında saklanan KPI ve eksik değerleri mevcut kuralla yeniden hesapla. Saklanan değer, bağımsız hesap ve boş hücreyi ayrı yaz. Doğru boş, hatalı boş, yanlış dolu ve eksik girdi ayrı sonuçlanır. Eksik değeri sıfır kabul etme. Kayıtlı girdi yoksa o şirket için ham doğruluğu BLOCKED bırak, şema taramasını PARTIAL olarak sürdür. Yeni şirket formülü ekleme. Ücretli yeniden analiz başlatma. 03-K01 … 03-K23 satırlarının her biri ya paket örnekte ya da kayıtlı gerçek örnekte bir sonuç taşır. İkisi de yoksa nedeni yazılır.

**Kabul** 23 satırın hiçbiri atlanmaz. Tam, kısmi, doğru boş, hatalı boş ve yanlış dolu sonuç sayıları dönem bazında verilir. Diğer finansal ölçüler 04 ve 05’e bağlanır.

### 04 | Puanlama, sınıflandırma ve karar kuralları

**04-A** IA sınıfı, Lynch tipi, ölçü işaretleri, belirleyici ölçüler, sektör istisnaları, araştırma sıralaması ve kart durumlarını ayrı izle. Kural dosyalarından eşik tablosu çıkar. Sınırın altı, eşitlik, üstü ve eksik veri girdilerini bağımsız beklenen sonuçla dene. Kalite sınıfı otomatik alım veya izlemeye alma doğurmasın.

**04-B** DD kurum tarafındaki altı kriter, en yüksek puan, gerekçeler, toplam, karar eşikleri, kırmızı bayrak, güven, bekleyen bilanço ve görüş geçmişini sına. Kurum görüşü ile Karar Masası kararını ayır. Puanlama dışarıda yapılıyorsa depoda doğrulayabildiğin aktarım ve toplama sınırını yaz.

**04-B1** `kurallar/puan.md` ve gerçek doğrulama yolunda altı tavanı (15, 15, 20, 15, 15, 20) doğrula. Bayrak yokken 49/50/69/70 için SAT/BEKLE/BEKLE/AL bekle. Geçerli kırmızı bayrakta SAT, yalnız sarı borç uyarısında puan kararı korunur. Panel çoğunluğu AL veya SAT ile çelişirse açıklama görünür ama karar değişmez. BEKLE otomatik çelişki değildir. Hong Kong kapanışı tarihli HKD kalır. Makro ve tema kartlarına hisse puanı veya AL/SAT rozeti eklenmez. Bu sonuçları 10-D’de arayüzle eşleştir.

**04-C** Aynı kartta örneğin %12,5 puanlama girdisi ve %12,0 dönem karşılaştırması oluştur. İki değerin farklı pencerelerde doğru yerde kaldığını test et. Kriterlerden biri eksikse sahte sıfır veya ortak puan oluşmasın.

**04-D** Research için zorunlu sentetik örneklerle aday seçimi, kaynak doğruluğu, ciddi olumsuz haber, geçmiş olayın tekrar sayılması, puan gerekçesi ve izlemeye geçişi dene. Haftalık karar, tema sınırı, isabet takibi ve yatırım öncesi kişisel soruları karar kayıtlarında ara. Otomatik kural, elle yürütülen süreç ve henüz onaylanmamış fikri ayrı raporla.

**04-D1** `agents/research/score.py` için mentions, tone, sector_tailwind, news_flow ve quick_health ölçülerini ayrı test et. Net ton −2/−1/+1/+2 olduğunda puanlar 0/1/1/2 olmalı. Ciddi olumsuz, önemli olumlu ve doğrulanamayan haberleri karşılaştır. Eksik ölçüden tam puan türetme. Toplamı ve gerekçeyi bağımsız hesapla.

**Kabul** Sınıf, karar ve sıralama için hangi girdinin sonucu değiştirdiği gösterilebilir. Puanlama verisi KPI boşluklarını kapatmaz.

### 05 | Buffett çalışması, tez ve kayıtlı cevaplar

**05-A** IA yol haritası §10.6 ile güncel uygulamayı karşılaştır. Her kimlik için soru veya kuralın tam yerini, tetikleyiciyi, yanıtı kimin verdiğini, saklama alanını, beklenen kanalı ve gerçekte görüneni raporla. Aşağıdaki dokuz gruptaki on kimlik aynı anda tek kartta görünmek zorunda değildir.

| Kimlik | Denenecek durum | Beklenen kanıt |
|---|---|---|
| 05-B1 | İlk tez. Müşteri kim, avantaj neden var ve kalıcı mı? Geçerli, desteksiz, reddedilmiş ve olmayan iddia. | Tür, gerekçe, kaynak ve kanıt durumu. Özel alıntıyı dışa verme. Hendek tek başına notu değiştirmesin. |
| 05-B2 | Tezin gerekçeleri, tezi bozacak üç koşul, avantajın aşınması. Sonraki dönemde kontrol. | İlk tez korunur. Yeni kontrol, bozulan koşul ve denetim ayrı izlenir. Analiz mesajı ve Ajan görünürlüğü için onaylı hedefle mevcut uygulamayı kıyasla. |
| 05-A4 | CapEx / gelir ve üç yıldaki yön, +5 yüzde puan sınırı. | Sermaye yoğunluğu, CapEx / faaliyet nakdi notu ve `capex_rising` uyarısı ayrılır. |
| 05-A1 | Şerefiye ve maddi olmayanlar hariç getiri. | 03-K15 ile ilişki ve puana etkisi kontrol edilir. |
| 05-C1 | ABD 10 yıllık faizine göre FCF getirisi. | +1 ve −2 puan eşikleri ile faiz yokken %5 ve %2 sınırlarını sına. |
| 05-D3 | Tutulan hissede gönderilmiş satış önerisi, yanıtsızlık, kısmi satış, gerekçeli erteleme, tetikleyicinin kalkması. | Haftalık takip, çarşamba mesajı, 1–24 ay erteleme ve tarihli özel not. DD’ye çıkmaz. |
| 05-E3 | Sentetik satın alma önizlemesi. | Not, fiyat satırı ve açık uyarılar teyitten önce görünür. Gerçek işlem oluşmaz. |
| 05-E1 | Portföyde sektör ağırlığı %30 altı, eşit ve üstü. | Tanımlı payda ve uyarı sınırı. Yalnız özel kanalda. |
| 05-F1, 05-F2 | Sentetik USD/TL portföyü, ilk alım, ilk pazar, yıl geçişi ve beş yıllık sayaç. | SPY, ABD enflasyonu, BES/TÜFE, altın ve yıllık özetin pencere ve para birimleri. Nakit girişini getiri sayma. Eksik enflasyonu sıfırlama. |

**05-B** İyi ve zayıf ölçütler, uyarılar, gerekçe gerektiren bulgular, kişisel düzeltme, takip soruları ve yanıtı bulunamayan durumları test et. Her kayıt için “hiç sorulmadı / soruldu ama cevap yok / cevap var ve saklanmadı / saklandı ama gösterilmiyor / gösterildi” ayrımını yap. Kullanıcıdan beklenen kararı model cevabıyla doldurma. Yönetim güveni gibi ayrıca otomatikleştirilmemiş soruları onaylı kapsamla karşılaştır.

**05-C** İzole kopyada geçmiş `card_entries`, tez durumları, `missing_data` ve `sell_questions` kayıtlarını salt okunur say. Her biri için 05-B’deki beş duraktan birini seç. Gerçek karttaki tarihli kayıt ile veritabanı satırı 07-H ile eşleşmelidir. Cevap metnini GitHub’a, sohbet özetine ve export’a taşıma. Özel portföy cevabının DD dosyasında olmadığını 09-C ve 09-F ile doğrula. Kayıt yoksa bunu boş ürün kararıyla doldurma. BLOCKED veya “hiç sorulmadı” yaz.

**Kabul** Tez metninin diskte bulunmasıyla komut, Telegram ve DD’de görünmesi ayrı değerlendirilir. Özel portföy yanıtlarının web’e gitmemesi zorunludur.

### 06 | Yapay zekâ, kanıt ve bağımsız denetim

**06-A** `agents/analysis/ai.py`, `figurecheck.py`, `shared/ai`, `shared/auditor` ve ilgili araştırma yollarında girdiyi, modele sorulanı, beklenen yanıt yapısını ve son kullanıcı metnini izle. Model gerçekten hangi finansal alanları görüyor? Komutun sonradan eklediği KPI bloğu modele de verilmiş mi? Bunu özellikle ayır.

**06-B** Sahte model ve saklanmış temiz örneklerle geçerli yanıt, kaynaksız iddia, yanlış sayı, yanlış dönem, bulunamayan alıntı, bozuk biçim, zaman aşımı, kısmi yanıt ve bütçe sınırını dene. Kaynak metnindeki talimat benzeri metinler kontrol akışını değiştirmesin. Yeniden deneme sayısını, kayıt durumunu ve çifte iş riskini izle. Ücretli çağrı yapma.

**06-C** Rakam denetimi geçtiği halde tez doğrulanamadığında genel sonucun kısmi kalmasını sına. Denetlenmedi, destek bulunamadı ve yanlış bulundu durumlarını ayır. Bir modeli diğerinin yanıtını tekrarladığı için bağımsız doğrulama sayma. Modelin kanıta erişimini incele.

**06-D** Boş yıllık dosya, yalnız ara dönem belgesi ve eksik alıntı ile denetim kapsamını sınırla. Yıllık kanıt gerektiren kontrol tam başarılı görünmemeli. Kısmi denetimin karta, komut yanıtına ve izinli aktarım alanlarına nasıl geçtiğini izle. 02-F borç kanıtını burada tekrar kullan.

**Kabul** Her iddia için kanıt durumu ve hatalı yanıtta sistemin davranışı açık. Sahte model testi yalnız entegrasyonu doğrular. Gerçek yanıt kalitesi için uygun geçmiş örnek yoksa bu kısım açık kalır. Geçmiş örneğin metni rapora kopyalanmaz. Sonuç ve kimlik yeterlidir.

### 07 | SQLite, kartlar, geçmiş ve işletim

**07-A** `shared/db`, `shared/drive`, `agents/analysis/card.py`, günlükler ve şema geçişlerini incele. İzole başlangıç, desteklenen eski şemadan geçiş, tekrar çalıştırma, bütünlük ve ilişki kontrollerini test et. Tarihsel FY ve aynı şirketin TTM kaydı birbirini silmesin. Beklenen geçmiş mali yılın son dönem eklenince kaybolmadığını göster. Bu yazma denemeleri üretim dosyasında yapılmaz.

**07-B** Sentetik şirket oluştur, ilk analizi yap, tarihli not ekle, aynı girdiyle tekrar dene ve sonraki dönemi işle. Kart başlığı, eklenen kayıtlar, son temel analiz, eski tez ve güncel uyarıların doğru okunduğunu göster. Kartın son kaydı bir kullanıcı notuysa finansallar kaybolmasın. Yarım yazma ve tekrar deneme halinde DB ile kart arasındaki farkı görünür kıl.

**07-C** Aday, izleme, arşiv ve geri alma akışlarıyla özel portföy defterini yalnız kurgu veride dene. İşlem geçmişi, geçersiz kılma, alış/satış, BES, altın, kur ve ağırlık hesabı, eksik fiyat, bülten zamanı, başarısız görev ve takılı çalışma durumlarını etkin özellikler ölçüsünde sınayarak 05 ile kanıt paylaş.

**07-D** Tek sentetik işlem dizisinde aynı tarih, tür, kod, miktar, fiyat ve ücretle tekrarlanan alışın 10 dakika içinde reddini, sınırı ve hemen sonrasını sına. Farklı bir miktar veya ücretin yanlışlıkla kopya sayılmadığını dene. İşlem günü, yeni para, temettü hak tarihi ve bölünme sırasını doğrula. Ayarlardaki %20 stopajı yalnız ilgili temettüye uygula. Tam yedi gün önceki kayıt eksikse yakın bir günü sessizce kullanma. Eksik kapanış sıfır değer veya sahte getiri üretmesin. 05-F1 ve 05-F2 için aynı zaman dizisini kullan.

**07-E** Hisse ağırlığının %25 altı, eşit ve üstünde yeni para önerisini test et. Hisse sınırını %30 sektör uyarısından ayır. 52 haftalık en yüksek haftalık kapanıştan %20 düşüşün altı, eşiği ve üstünde alarmı kontrol et. Bölünme haftası, aynı düşüşte tekrarlama, yeni zirve ve yeniden düşme davranışını dene. Dört hafta pahalı kalma ve sıralama ölçütlerini güncel kuralla karşılaştır.

**07-F** Geçici veritabanında 15 → 16 → 17 geçişini ve varsa daha güncel sürümleri sına. 16’da `manual_status`, `auto_watch_from`, `desk_status` ile özel izleme durumunun görünürlüğünü test et. 17’de `command_log` → `runs` → `card_entries` → `audits` bağını doğru analiz, tez aşaması ve hendek gerekçesiyle eşleştir. Eski boş bağlantılar tahminle doldurulmasın. Sonraki kullanıcı notu ve yeni analiz eski denetimi yanlış karta bağlamasın.

**07-G** Üretim veritabanını salt okunur açıp SQLite yedek komutuyla denetim klasörüne kopyala. Kopyada `integrity_check`, `foreign_key_check` ve `user_version` çalıştır. Tablo satır sayılarını üretimdeki salt okunur sayımlarla aynı dakikada karşılaştır. Sayılar ayrışırsa kopyayı bir kez yenile. İkinci ayrışma FAIL veya BLOCKED olur, üretime yazarak düzeltilmez. Veri doğruluğu bu kopyadan okunur. Yazma testleri kopyanın ikinci bir geçici kopyasında yapılır. Üretim dosyasının boyutu, bütünlüğü ve SHA’sı kopyadan sonra tekrar okunur. Değişmişse olayı kaydet ve dur.

**07-H** Gerçek kart dosyalarını salt okunur oku. Başlıktaki `status`, `in_portfolio`, `lynch_type`, `grade`, `last_entry` ve `sector` alanlarını `stocks` satırıyla karşılaştır. Tarihli kayıtları `card_entries` ile say ve tarih üzerinden eşleştir. Kartta olup veritabanında olmayan, veritabanında olup kartta olmayan ve başlığı farklı olan kayıtları ticker ve alan adıyla yaz. Not gövdesini rapora alma. Eşleşmeyen özel notun varlığını söyle, metnini söyleme. Drive içindeki gerçek kartı düzenleme.

**Kabul** Yeni kayıt, önceki kayıt ve güncel görünüm mutabık. Aynı işlemin tekrarında beklenmedik çoğalma yok. Üretim veritabanı hakkında yalnız eldeki kopya ve salt okunur sayım kadar hüküm verilir.

### 08 | Komutlar, Hermes ve Telegram

**08-A** `shared/commands` kayıt tablosundaki her etkin komutu bilgi, önizleme, değişiklik veya geri alma olarak sınıflandır. Menüde görünen ama uygulanmamış komutları ayır. Hatalı parametre, iptal, teyit, tekrar, geçmiş ve yetki sınırlarını küçük veriyle sına. Değişiklik yapan komutların teyitli hali yalnız tamamen izole test içinde kullanılabilir.

**08-B** Kayıtlı gösterge cevapları için `shared/commands/stocks.py` ve KPI yolundan düz metin `card` ve `analyze` akışlarını izle. Analiz komutunda önce önizleme, ardından yalnız sahte model ve geçici verilerle teyitli yol. Doğrudan analiz modülünü, ortak komut cevabını ve Hermes’in kullanıcıya yazdığını ayrı kaydet. Gerçek MU için ücretli yeni analiz başlatma. Kayıtlı cevap 05-C ve 03-F ile okunur.

**08-C** 23 başlığın ad, sıra, değer, birim, tarih, eksik değer, net nakit, hendek ve fiyat tarihini kontrol et. Son dönem özeti ile beş yıllık tam tabloyu karıştırma. Uzun mesajda uyarı ve satış sorusu korunmalı, gerektiğinde doğru karta yönlendirme çalışmalı. Yönlendirilen kartın tekrar kendisine yönlendirerek sonuçları kaybetmediğini sına. Serisiz ve kapsam dışı kartları da dene.

**08-D** Yeni sohbet varsayımıyla şu doğal dil örneklerini değerlendir. “MU için hangi 23 göstergeyi hesapladın?”, “Üç yıllık EPS neden boş?”, “Tezin gerekçeleri ve bozulacağı üç koşul ne?”, “Hangi rakam şüpheli?”, “Son mali yıl mı, son 12 ay mı?” Her yanıtın kayıtta dayanağı var mı? Önceden öğretilmiş sohbet cevabını bağımsız ajan bilgisi sayma. Hermes’in gerçek sohbet kaydı yoksa gerçek Hermes davranışını BLOCKED bırak ve 11-E’ye devret.

**08-E** Haftalık sayım, sabah bülteni, açık sorular, pazar özeti ve bildirimleri sahte saat ve yerel alıcıyla dene. Çift gönderim, hatalı tarih ve uyarıların kesilmesine bak. Gerçek hesaba mesaj atma.

**08-F | search** `shared/commands/search.py` ve sahte haber/arama sağlayıcısıyla Türkçe yanıtı test et. 300/301 karakterlik sorular, kaynak satırları, var olmayan kaynak numarası, başka kaynaktan alınıp yanlış satıra bağlanan sayı ve kaynakta bulunmayan sayıyı dene. Tavsiye satırı çıkmalı. Sayı veya kaynak sorunu uyarı üretmeli. 1.400 karakter sınırını yalnız yanıt gövdesinde, tam satır kesimiyle sınayarak kaynaklar ve uyarıları ayrı değerlendir.

**08-G | Sabah bülteni** Kayıtlı piyasa girdileri, Japonya 10 yıllık faiz örneği ve sahte yazar kullan. Kaynakta olmayan sayı, tavsiye, çeviride değişen rakam, oran ile baz puan ayrımı, eksik kaynak ve yazar hatası dene. Geçersiz cümlenin geçerli bulgu gibi sunulmamasını ve hangi katmanda elendiğini doğrula. Aynı gün normal tekrarda saklanan metin dönmeli. Başarısız yazar durumunda rakamlar uyarıyla dönmeli, hatalı bülten kalıcı olmamalı. Gerçek gönderim ve günlük model çağrısı yok.

**08-H | Açık kalemler** `shared/open_items.py` ile çarşamba çıktısında açık satış sorularının en üstte, diğer kalemlerin hisseye göre gruplanmış olduğunu kontrol et. İzlenmeyen aday sorusunun 27, 28, 29 günlük durumunu, arşivleme ve takip edilen şirket istisnasını sına. “Açık iş yok” ve uzun metin durumlarını dene. `keep` komutunun kayıt tablosu, menü ve gerçek Hermes erişimini ayrı belirt. 05-D3 kapsamında 0/1/24/25 ay, gerekçesiz cevap, tekrar sorulma ve geri alma kanıtlarını kullan.

**08-I | Hermes yönlendirmesi** Düz metin ile eğik çizgili biçimi ayır. `help`, `status`, `model`, `undo` ve eşdeğer doğal dil isteklerinde IA komut kaydı, Hermes’in kendi komutu ve gerçekten çağrılan işlevi ayrı kanıtla. Yanlış sisteme giden komutla uygulama hatasını karıştırma. Gerçek bot kanıtı olmadan yalnız yerel yorumlayıcı geçebilir.

**08-J | Zamanlanmış işler** `docs/SCHEDULE.md`, `settings.yaml` ve giriş modüllerini eşleştir. İnceleme sürümündeki dokuz işi tek tek kaydet. Sahte saat ve sahte çıkış kullan. Her satırda çalışma zamanı, başarısızlık, tekrar ve sessiz/mesajlı çıkış şartını izle. Canlı zamanlayıcıyı başlatma. Bir işin belgelenmiş olması Air’de gerçekten çalıştığını kanıtlamaz.

| Kimlik | İş ve beklenen Türkiye saati | Asgari kontrol |
|---|---|---|
| J01 | Fiyatlar, her gün 03.00 | Eksik fiyat, hata bildirimi ve başarıda sessizlik |
| J02 | Yedek, her gün 04.00 | Yalnız sentetik veriyle yedek ve geri okuma, hata ve sessizlik |
| J03 | Eye, 07.00 / 13.00 / 20.00 | 02-D ve 02-D1, ilk tarama ve ödeme duvarı |
| J04 | Saatlik uyarı, her saat 05 geçe | Yeni olay, mükerrer uyarı, bütçe ve denetçi uyuşmazlığı |
| J05 | Pazar zinciri, 09.00 | İş sırası, ara hata, haftalık özet ve ilk pazar ayrımı |
| J06 | Hafta içi bülten, 08.10 | 08-G, hafta sonu ve parçalanan metin |
| J07 | Çarşamba açık işler, 20.00 | 08-H ve 05-D3 |
| J08 | Pazar geçici aktarım, 12.00 | 09-D, zincir bitmiş veya sürüyor |
| J09 | Pazartesi kesin aktarım, 00.05 | 09-D, yeni hafta sınırı ve önceki hafta kapanışı |

Saat veya iş sayısı onaylı yeni sürümde değişmişse sözleşmeyi kaydet. Eski takvimi zorla uygulama.

**08-K** Air’de Hermes’in yüklü komut listesini, iş tanımlarını ve varsa yerel teslim günlüklerini salt okunur oku. Her J01–J09 satırı için tanımdaki saat, son kayıtlı sonuç ve beklenen modül ayrı yazılır. Tanım yoksa BLOCKED. Günlük varsa teslim izi kullanıcıdan gelen canlı kanıttır. Yeni Telegram mesajı gönderme. `help`, `status`, `model` ve `undo` için 08-I ayrımını gerçek Hermes tanımıyla tekrar değerlendir. Düz metin komut ile eğik çizgili Hermes komutunu karıştırma.

**Kabul** Uygulamanın hesapladığı, modelin gördüğü, komutun döndürdüğü ve kullanıcının aldığı içerik dört ayrı sütunda. Kayıtlı gösterge cevabının her Buffett yanıtını taşıdığı varsayılmaz. Belgelenmiş eksikle, yeni görünürlük isteğini ayır.

### 09 | Decision Desk’e aktarım ve mahremiyet

**09-A** Önce `DECISION_DESK_DIR` üzerinden `tests/export/test_comparison_bridge.py` içinde gerçek Node alt işleminin çalıştığına ve `site/agents/temel.js` içindeki `kartDosyasi` işlevine ulaştığına dair süreç çıktısı veya bağımsız iz kaydı al. Değişken yokken Python testi geçebilir. Node adımı kanıtlanamazsa köprü PASS olamaz. Ön koşul yoksa BLOCKED, okuyucu reddi beklenmeyen biçimde oluştuysa FAIL yaz. IA `shared/export` üreticisinden geçici belge oluştur. Gerçek DD okuyucusu ve doğrulayıcıdan geçir. Yalnız şema benzeri bağımsız bir taklitle yetinme. Şema 4, şema 5, serisiz kart, kısmi denetim, kapsam dışı, desteklenmeyen sürüm, eksik fiyat ve eski kartların birlikte okunuşunu sına. Diğer desteklenen sürümleri de envantere göre ekle.

**09-B** Kart → izinli alan → haftalık çıktı → `cards/latest.json` → okuyucu boyunca kimlik, sayı, tarih, null, denetim durumu, uyarı, fiyat ve seri eşitliğini sınayarak ilk kaybı göster. Tekrar aktarımda aynı içerik gereksiz yeni kayıt yaratmasın. Ajan takip verisini ve diğer etkin dışa aktarımları da doğrula.

**09-C** En az sekiz bağımsız negatif vaka için kapsama kanıtı oluştur. Geçerli mevcut vakaları aynen kullan, yalnız eksik katmanları tamamla. Belge kökü, kart kökü, `analysis` ve iç alt nesnelerin her birine iki farklı sentetik yasaklı alan ekle. Üretici ve okuyucuyu ayrı sına. Üretici reddetse bile bozuk belgeyi doğrudan okuyucuya ver. Portföy, adet, kişisel not, ham metin ve gizli işaretlerin dosyaya, tarayıcıya veya loga çıkmadığını kontrol et. Geçersiz sayı ve bozuk tarih denemelerini ayrıca kaydet.

**09-D | İki farklı aktarım** `shared/export/run.py` adaylar için `candidates/` altında şema 1 üretir. `shared/export/cards.py` güncel kartlar için `cards/` altında şema 5 üretir. Tarihsel 1–4 desteğini gerçek okuyucularında ayrıca dene. Şema numarasından tek başına dosya türü çıkarma. Pazar başarılı zincirden sonra geçici, pazartesi önceki hafta için kesin kayıt bekle. Zincirin seçtiği Counter, son başarılı çalışma ve `no_run` yollarını ayrı oluştur. Kesinleşmiş eski haftaların ve kaynak dosyalarının hash’leri korunmalı. `cards/latest.json` uygun en yeni haftayla uyuşmalı. Gerçek geçmişi yeniden üretme.

**09-E | Yayın taklidi** `shared/export/publish.py` için yalnız izole geçici dizinler ve sahte Git işlemleri kullan. Gerçek yayın komutunu, gerçek uzak ucu veya Air’deki `decision-desk-publish` kopyasını açıp yazma. Ağ ve gerçek yazma çağrılarını test alıcısına yönlendir. Beklenen değişiklikte yalnız iki izinli veri klasöründe JSON seçilsin. Değişiklik yoksa gereksiz gönderim olmasın. Kirli kopya, yanlış dal, yasaklı dosya, doğrulayıcı reddi ve ilk gönderimin reddedilmesi yollarını sına. Yeniden denemede eşitleme ve doğrulama sırasını izle. Sahte uç başarısını yayın kanıtı olarak kullanma.

**09-F** Air’deki gerçek `Investing/Export/cards` ve `Investing/Export/candidates` dosyalarını salt okunur oku. Aynı haftayı yayın kopyasındaki `veri/analiz` ağacıyla ve erişilebiliyorsa GitHub `main` üzerindeki JSON ile karşılaştır. Şema, hafta, `final`, şirket sayısı, ticker kümesi ve içerik hash’i ayrı yazılır. Kart sayısı ile temel analiz, dolu `comparison`, TTM ve tarihli değerleme sayıları ayrı kalır. Portföy alanı, adet, kişisel not veya ham metin herhangi bir halkada görünürse P0 kaydet. Dosyaları yeniden üretme ve yayınlama. GitHub’da duran dosya canlı sitede yüklendiğini kanıtlamaz. Canlı site 10 ve 11-C’de ayrı kalır.

**Kabul** Kart sayısı ile temel analiz, dolu `comparison`, TTM ve tarihli değerleme sayıları ayrıdır. Dışarıya yasak veri çıkması kritik bulgudur.

### 10 | Web, mobil ve görünen sayılar

**10-A** DD `site/sirket.js`, uygulama, Ajan okuyucusu ve stil dosyalarını izle. Yerel derlemeyi yalnız yerel adreste aç. Gerçek tarayıcıda 390 ve 1440 piksel aynı öncelikte, 360 piksel dar ekran kontrolü. Kullanılan tarayıcıyı, görünüm boyutunu ve veri kaynağını yaz. Ekran görüntüsü tek başına tıklama kanıtı olamaz. Canlı siteyi bu yerel sunucunun yerine koyma.

**10-B** Şirketler listesinde arama, filtre, son yedi gün, puan dağılımı, en çok dört sütun, iki yönde sıralama, boşların sonda kalması ve karşılaştırmaya ekleme/çıkarma. `iren`, `IREN`, `İren` ve `ıren` aynı sonucu vermeli. Ajan dosyası hiç yüklenemediğinde ve doğrulamayı geçemediğinde ayrı uyarı ve çalışır kurum tarafı beklenir.

**10-C** MU için Micron ve Micron Technology Inc kayıtlarını mevcut veride ara. Kod, borsa ve normalize edilmiş adı, oluşturulan her rotayı ve şirketlerin hangi taraftan veri taşıdığını göster. Aynı kod farklı borsa, belirsiz borsa ve aynı borsa farklı isim senaryolarını test et. Kural gereği ayrılma ile yanlış şirkete yönlenmeyi ayır. Eski adres, geri tuşu, sekme bağlantısı ve karşılaştırma seçimini dene. Kendi başına birleştirme kuralı icat etme.

**10-C1** Onaylı 17 Aralık kuralında normalize adları farklı kalan Micron ve Micron Technology Inc, aynı kod ve borsada bile ayrı satırdır. Bu girdilerde ayrılma beklenir. Kullanıcının KPI’ya hangi satırdan ulaştığını yaz. Eski `#/hisse/<kod>` yolu tek kayıt için o kaydı, birden çok kayıt için seçimi açmalı. Yanlış şirket içeriği gösterilirse bunu ayrıca değerlendir. Ertelenen yeni yönlendirme tasarımını şart koşma.

**10-D** Özet, Finansallar, Puanlama ve Raporlar sekmelerini iki kaynak, yalnız IA, yalnız DD, analiz bekleyen ve serisiz kartla sına. Uyarılar, kısa kriter puanları, altı ayrı kriter, Ajan sınıfının dayanağı, en yeni günün kurum görüşleri ve her birinin kendi hedef fiyatını doğrula. Makro, tema, uzun rapor, bağlantılar ve Ajan takip ekranlarında hafta, geçmiş, eksik veri ve kaynak filtrelerini test et.

**10-E** Finansallar ve Karşılaştır’da sekiz başlık, 23 gösterge, 2–4 şirket, beşinci seçim sınırı ve 1/3/5 yıl pencereleri. En güncel dönem önce görünmeli. Son dönem seçimi TTM varsa onu, tüm TTM serisi yoksa son FY ve tarihini gösterir. TTM içindeki tek boş hücre yıllık değerle doldurulamaz. Son mali yıl seçimi yalnız 03-K05, 03-K06, 03-K07, 03-K09, 03-K10, 03-K12, 03-K13, 03-K14, 03-K15, 03-K17 ve 03-K18’i değiştirir. 03-K08’in iki penceresi, 03-K16’nın toplam değişimi ve değerlemenin fiyat tarihi korunur.

**10-F** Kaynak JSON ile tarayıcıdaki gerçek hücreleri otomatik eşleştir. Örneğin 0,125 → %12,5. Sıfır, eksi, para, kat, yıl, PEG, seri bulunmaması ve kaynak bulunmaması ayrılır. Nakit marjı serilerinde yüzde, fiyat günü farkı ve tablo kaydırmasında satır adlarını kontrol et. Sekmeye dokunma, klavye, koyu tema, konsol, sayfa taşması, iç içe kaydırma ve mobilde kesilen Eksik veri sekmesini sına.

**Kabul** Her iki genişlikte değer ve etkileşim kanıtı var. Tarayıcı çalışmadıysa JS testlerini ayrı raporla. Yerel örnek ile yayımlanmış veri görünümüne ayrı sonuç ver.

### 11 | Uçtan uca kabul ve nihai rapor

**11-A** Aynı şirket ve dönem için kanıt zinciri kur. Ham kaynak → seçilmiş finansal girdiler → bağımsız hesap → IA sonucu → DB ve kart → komut → izinli export → gerçek DD okuyucusu → yerel tarayıcı. Telegram çıktısı komuttan ayrılan bir daldır. Yayın verisi ve canlı site de ayrı dallardır. Her bağlantıda ortak kimliği, tarihi ve ilk farkı göster. Başka şirketten alınan parçalarla tek bir zincir tamamlanmış gibi gösterme.

**11-B** En az üç senaryo çalıştır. MU için yıllık seri ve eksik büyümeyi, ikinci şirkette son 12 ayı, üçüncü örnekte eski veya tek kaynaklı kartı sına. Aynı kanıtları kullan. MU ham girdileri yoksa kanıtın başladığı noktayı belirt. Kurgu uçtan uca koşuyu gerçek MU teyidinden ayır.

**11-C** Şema 4 dosyası ile 17 Aralık şema 5 dosyasını tarih ve sürüme göre ayır. Yerel JSON, GitHub `main` JSON ve giriş sonrası sitenin gerçekten yüklediği JSON için şema, sürüm, şirket sayısı, MU kimliği ve `comparison` varlığını ayrı yaz. Eski kayıt veya bir erişim ekranı canlı kabul değildir. GE geçmiş tarihleri, üretim hisse ölçeği ve MCD, Eye oturum durumu ve gerçek bülten teslimi için kanıt yoksa ilgili canlı kontrolü BLOCKED bırak. Air sürümü, son kayıt, Hermes yanıtı, yayımlanan dosya ve kullanıcı ekranı için varsa tarihli ve güvenli kanıtları sürümle eşleştir. Önceki MU yanıtı bir geçmiş gözlemdir. Erişim yoksa ayrı “Canlıda kalan kontroller” bölümüne yalnız eksik kontrol için Hermes’e verilecek kısa, salt okunur metni hazırla. Yeniden analiz, veri yazma, gizli bilgi okuma, otomatik yayın veya tekrar ücretli çağrı isteme. Cloudflare oturum ekranını uygulama görünümü sayma.

**11-D** 08-J dokuz iş, 09-D iki veri ailesi, 09-E yayın taklidi ve kapsam görüşündeki on bulgunun her biri için raporda kanıt ya da açık engel olduğunu doğrula. Genel karardan önce envanterde boşta kalan testleri tamamla. Kayıtlı 23 göstergenin her birine, dokuz gruptaki on Buffett kimliğine, aktif komutlara ve her ekrana sonuç bağla. Kaynak ağaçlarında değişiklik olup olmadığını, test dışı etkileri ve doğrulanamayan noktaları bildir. Aynı kök nedenden gelen tekrarları tek bulguya bağla.

**11-E** Rapor tamamlanmadan önce her BLOCKED satırı Air kanıtıyla yeniden değerlendir. İzole DB, gerçek kart başlığı, gerçek export, Hermes tanımı veya yerel günlük engeli kaldırıyorsa kontrolü ilgili aşamadaki kabul şartıyla yeniden çalıştır. Kanıt hâlâ yoksa BLOCKED kalır ve tek eksik okuma adımını yaz. PASS olmuş testi bu yüzden tekrarlama. Üretime yazarak veya ücretli çağrıyla engeli kaldırma. Ayrı onay verilmemişse o yol açık kalır.

**Kabul** Kullanıcı her konu için “Nerede görebilirim, ne eksik, gerçekten denendi mi?” sorularının yanıtını tek raporda bulur.

## 6. Sonuçları birleştirme

- Anlamlı sonucu olan en küçük test kimliğini bir kez say. Alt testler ile üst paket toplamını iki kez toplama. Bir testi başka aşamada kullandıysan aynı kimliğe bağlantı ver.
- Bir aşamada en az bir FAIL varsa aşama FAIL olur. Uygulanabilir kontrollerin tamamı engelliyse BLOCKED, bir kısmı kanıtsızsa PARTIAL, tümü doğrulandıysa PASS. N/A ancak aşamanın tamamı gerekçeli şekilde kapsam dışındaysa kullanılır.
- **P0** özel veri sızıntısı, izinsiz canlı değişiklik veya işlem. **P1** yanıltıcı finansal değer, yanlış şirket, veri kaybı, doğrulanmamış iddiayı doğrulanmış gösterme veya kritik akışın çalışmaması. **P2** eksik görünürlük ya da kullanım kaybı. **P3** düşük etkili metin veya görsel sorun. Etkiye göre gerekçelendir.
- **KABUL EDİLMEDİ** açık P0/P1 veya zorunlu mali doğruluk, mahremiyet ya da uçtan uca işlev hatası varsa. **KARAR İÇİN KANIT EKSİK** bu tür hata gözlenmemiş ancak gerekli kanıtlar eksikse. **KOŞULLU KABUL** zorunlu kanıtlar tam, yalnız düşük etkili açıklar kalmışsa. **KABUL** tüm uygulanabilir şartlar sağlanmışsa.
- Yerel ve canlı kararları ayrı yaz. Canlı kanıt eksikse sistemin tamamına KABUL verme. Bir koşunun tamamlanması, her kontrolün geçtiği anlamına gelmez.
- Son sohbet cevabı Türkçe ve en çok 10 satır olur. Rapor Air’de kalır. Gerçekten biten aşama sayısı, iki ayrı karar, en önemli üç bulgu ve sıradaki küçük adım yeterlidir.

## 7. İncelemeye başlangıç noktaları

Bunlar araştırma ipuçlarıdır. Yeni koşunun sonucu olarak kopyalanamaz.

- IA `DECISIONS.md`, `docs/YOL_HARITASI_v2.md` özellikle §3, §10.2 ve §10.6, `docs/GLOSSARY.md`, `docs/SCHEDULE.md`, `STATUS.md`.
- DD `DECISIONS.md`, `PLAN.md` ve arayüz sözleşmesi. Okuyucu, şirket sayfası, arama ve devir kayıtlarını ayrıca tara.
- 17 Aralık aktarımı için önceki raporda şema 5, 81 kart ve yalnız MU’da dönem serisi bildirilmiş. 3 Eylül 2026 FY, 16 Aralık fiyatı, 17 Aralık analizi ve kısmi denetim. Geçmiş örnekte faaliyet marjı %74,59, F/K 11,17, üç yıllık nakit dönüşümü %61,11. Bu üç değer sadece aynı kayıt için aktarım kontrolüdür.
- Güncel depoda başka değerler varsa önce sürümü, girdi tarihlerini ve şirket kimliğini karşılaştır. Bu plan onaylı kararların veya ham finansal kayıtların yerine geçmez.

**Onay kaydı**  
Sürüm 1.1. 1.0 adayının kapsamı korundu, yürütme Air’e alındı, sekiz gerçek sistem kontrolü eklendi. Hazırlık testi başlatmaz. Kullanıcının `BAŞLA` mesajı ve bu dosyanın hash’i koşu kaydına geçer. Uygulama değişikliği için bu onay geçerli değildir.
