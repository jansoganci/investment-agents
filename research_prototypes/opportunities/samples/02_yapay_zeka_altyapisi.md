# Veri merkezi siparişleri bellek, trafo, soğutma ve elektrikte talebi büyütüyor

> ⚠️ **SENTETİK SENARYO — DENEYSEL PROTOTİP.** Şirketler, rakamlar, fiyatlar ve olaylar uydurmadır; gerçek haber ya da gerçek piyasa verisi değildir. Bu bir al / sat önerisi değildir.

**Veri kesim günü:** 2030-03-10 · **Karar:** Şimdi araştır · **Yenilik:** yeni · **Karşı inceleme:** Şimdilik ayakta · 4 alternatif sınanmadı · **Sonraki gözden geçirme:** 2030-04-09

**Neden bu karar:** Tüm kapıları geçti.

**Tez (sentetik senaryoda elle yazıldı):** Siparişler iptal edilmez ve yeni kapasite gecikirse, darboğazdaki tedarikçiler (trafo, bellek) fiyat gücü kazanabilir.

## 1. Ne biliyoruz?

| Tarih | Kaynak | Tür | Durum | İfade |
|---|---|---|---|---|
| 2030-01-08 | Sentetik sektör görünümü | ikincil | beklenti (olay öncesi) | Trafo siparişlerinin 2029 düzeyine yakın kalması bekleniyor. |
| 2030-01-25 | Sentetik ekipman birliği | ikincil | doğrulanmış | Yıllık küresel büyük trafo üretimi 900 GVA. |
| 2030-02-26 | Kurgu Grid Equipment sipariş açıklaması | birincil | doğrulanmış | Veri merkezi müşterilerinden yıllık 120 GVA ek sipariş imzalandı. |
| 2030-02-28 | Sentetik şebeke operatörü | birincil | doğrulanmış | Yeni veri merkezi bağlantı sözleşmeleri imzalandı. |
| 2030-03-05 | Sentetik bulut şirketi açıklaması | birincil | karar / plan (henüz olmadı) | Gelecek yıl için veri merkezi yatırım planı yükseltildi. |
| 2030-03-06 | Sentetik ekipman birliği | ikincil | doğrulanmış | Büyük trafo teslim süresi 36 aya çıktı; yeni fabrikalar 2033'ten önce devreye girmiyor. |

## 2. Olay önemli ve yeni mi?

| Soru | Cevap | Dayanak |
|---|---|---|
| Ne değişti? | Evet | gerçekleşmiş olgu (2030-02-26, 2030-02-28) |
| Ekonomik olarak önemli mi? | Evet | 120 / 900 GVA/yıl = %13.3 (önerilen sınır %1.0) (2030-01-25, 2030-02-26) |
| Geçici mi, yapısal mı? | Yapısal | 36 ay (2030-03-06) |
| Önceden ne bekleniyordu? | Beklenmiyordu | Trafo siparişlerinin 2029 düzeyine yakın kalması bekleniyor. (2030-01-08) |
| Ne kadarı fiyatlanmış olabilir? | Az hareket | SYN.GRID +5.7%, ölçüt +1.0% (ilk haber 2030-02-26; 4 seriden en büyük fark). Fiyat hareketi, bilginin fiyatlandığının kanıtı değildir |
| Tez sınanabilir mi? | Evet | ölçüsü, sınırı ve tarihi olan 2 koşul |

## 3. Aktarım zinciri

**Baskı (Yapay zekâ altyapısı):** talep tarafı olumlu. Arz, talep ve stok baskıları ayrı tutulur; tek bir yön skoruna toplanmaz.

| Şirket | Rol | Yön | Halka | Güven | Yol |
|---|---|---|---|---|---|
| Kurgu Alüminyum Corp. | tüketici (girdi alan) | talep: olumsuz | 2 | **varsayım** | Yapay zekâ altyapısı —[talebini artırır]→ Elektrik —[girdi olarak kullanır]→ Kurgu Alüminyum Corp. |
| Kurgu Cooling AG | tedarikçi (talepten yararlanan) | talep: olumlu | 2 | belgeli | Yapay zekâ altyapısı —[talebini artırır]→ Veri merkezi soğutma —[üretir]→ Kurgu Cooling AG |
| Kurgu Grid Equipment Inc. | tedarikçi (talepten yararlanan) | talep: olumlu | 2 | belgeli | Yapay zekâ altyapısı —[talebini artırır]→ Şebeke ekipmanı (trafo) —[üretir]→ Kurgu Grid Equipment Inc. |
| Kurgu Bellek Semiconductor | tedarikçi (talepten yararlanan) | talep: olumlu | 2 | belgeli | Yapay zekâ altyapısı —[talebini artırır]→ Yüksek bant genişlikli bellek —[üretir]→ Kurgu Bellek Semiconductor |
| Kurgu Elektrik Utility | tedarikçi (talepten yararlanan) | talep: olumlu | 2 | belgeli | Yapay zekâ altyapısı —[talebini artırır]→ Elektrik —[üretir]→ Kurgu Elektrik Utility |

En çok 2 halka; 3. halka yalnız yolun tamamı belgeliyse. Sınır yüzünden kesilen yol sayısı: 5. Yön, araştırılacak yöndür; büyüklük değildir.

## 4. Finansal maruziyet

Hesap yalnız gerekli rakamların hepsi kaynaklıysa yapılır. Senaryo: olayın yönünde %10 fiyat hareketi.

### Kurgu Alüminyum Corp. — tüketici (girdi alan)

- **Bilinmiyor:** girdinin maliyetteki payı, satış maliyeti / gelir, korunma (hedge) oranı, maliyeti müşteriye yansıtma oranı, stok (ay).
- **Hesap yok:** girdi payı ya da maliyet tabanı bilinmiyor.

### Kurgu Cooling AG — tedarikçi (talepten yararlanan)

- **Bilinmiyor:** ilgili segmentin gelir payı, sipariş defteri, kapasite kullanımı, yatırım harcaması ihtiyacı.
- **Hesap yok:** bu rolde sonuç fiyata değil miktar ve siparişe bağlı.

### Kurgu Grid Equipment Inc. — tedarikçi (talepten yararlanan)

| Ölçü | Değer | Dönem | Kapsam | Kaynak |
|---|---|---|---|---|
| ilgili segmentin gelir payı | %64 | FY2029 | Power segment | sentetik 10-K |
| sipariş defteri | 14.2 bn USD | FY2029 | konsolide | sentetik 10-K |
| kapasite kullanımı | %96 | FY2029 | konsolide | sentetik 10-K |
| yatırım harcaması ihtiyacı | 1.1 bn USD | FY2029 | konsolide | sentetik 10-K |

- **Hesap yok:** bu rolde sonuç fiyata değil miktar ve siparişe bağlı.

### Kurgu Bellek Semiconductor — tedarikçi (talepten yararlanan)

| Ölçü | Değer | Dönem | Kapsam | Kaynak |
|---|---|---|---|---|
| kapasite kullanımı | %93 | FY2029 | konsolide | sentetik 10-K |
| yatırım harcaması ihtiyacı | 12 bn USD | FY2029 | konsolide | sentetik 10-K |

- **Bilinmiyor:** ilgili segmentin gelir payı, sipariş defteri.
- **Hesap yok:** bu rolde sonuç fiyata değil miktar ve siparişe bağlı.

### Kurgu Elektrik Utility — tedarikçi (talepten yararlanan)

- **Bilinmiyor:** ilgili segmentin gelir payı, sipariş defteri, kapasite kullanımı, yatırım harcaması ihtiyacı.
- **Hesap yok:** bu rolde sonuç fiyata değil miktar ve siparişe bağlı.

## 5. Yatırım araçları

| Araç | Tür | Maruziyet türü | Agent 3 | Ayrıca araştırılmalı |
|---|---|---|---|---|
| Kurgu Alüminyum Corp. (`SYN.ALUM`) | ABD hissesi | Dolaylı: şirket riski ve kaldıraç | ✅ destekliyor | filing, maruziyet rakamları, değerleme |
| Kurgu Cooling AG (`SYN.COOL`) | ABD dışı hisse | Dolaylı: şirket riski ve kaldıraç | ⛔ desteklemiyor: ABD'de kote değil, SEC filing yok | yerel dil raporları, muhasebe, kur, erişim |
| Kurgu Grid Equipment Inc. (`SYN.GRID`) | ABD hissesi | Dolaylı: şirket riski ve kaldıraç | ✅ destekliyor | filing, maruziyet rakamları, değerleme |
| Kurgu Bellek Semiconductor (`SYN.MEM`) | ABD hissesi | Dolaylı: şirket riski ve kaldıraç | ✅ destekliyor | filing, maruziyet rakamları, değerleme |
| Kurgu Elektrik Utility (`SYN.UTIL`) | ABD hissesi | Dolaylı: şirket riski ve kaldıraç | ⛔ desteklemiyor: iş modeli kapsam dışı (kamu hizmeti) | filing, maruziyet rakamları, değerleme |

## 6. Tezi çürütme

### Başka açıklamalar

| Alternatif | Durum | Ayırt edecek veri / ölçüm |
|---|---|---|
| Olay değil, genel emtia / piyasa yükselişi (dolar, faiz) | kontrol edilmedi | emtia ve sepet fiyatı |
| Müşteriler aynı ihtiyacı iki kez sipariş ediyor; siparişler sonra iptal olur | kontrol edilmedi | iptaller, sipariş / fatura oranı |
| Yeni kapasite gelir ve fiyat gücünü alır | kontrol edilmedi | açıklanan kapasite ve tarihleri |
| Alıcılar yatırım planlarını kısar | kontrol edilmedi | alıcıların sonraki yatırım planı |

### Karşı kanıt

- Kayıtlı karşı kanıt yok. Bu, karşı kanıt olmadığı anlamına gelmez.

### Eksik kanıt

- Cevabı bilinmeyen sorular: yok
- Maruziyet rakamı eksik şirket: 4 / 5

### Geçersizlik koşulları

| Koşul | Son tarih | Durum |
|---|---|---|
| Büyük alıcılar yatırım planını aşağı çekerse tez düşer | 2030-10-31 | henüz gerçekleşmedi |
| Siparişlerin %10'undan fazlası iptal edilirse çifte sipariş vardı demektir | 2031-03-31 | henüz gerçekleşmedi |

## 7. Sıradaki araştırma işleri

1. Kurgu Alüminyum Corp.: girdinin maliyetteki payı, satış maliyeti / gelir, korunma (hedge) oranı, maliyeti müşteriye yansıtma oranı, stok (ay) bul.
2. Kurgu Cooling AG: ilgili segmentin gelir payı, sipariş defteri, kapasite kullanımı, yatırım harcaması ihtiyacı bul.
3. Kurgu Bellek Semiconductor: ilgili segmentin gelir payı, sipariş defteri bul.
4. Kurgu Elektrik Utility: ilgili segmentin gelir payı, sipariş defteri, kapasite kullanımı, yatırım harcaması ihtiyacı bul.
5. Alternatifi sına (Olay değil, genel emtia / piyasa yükselişi (dolar, faiz)): emtia ve sepet fiyatı.
6. Alternatifi sına (Müşteriler aynı ihtiyacı iki kez sipariş ediyor; siparişler sonra iptal olur): iptaller, sipariş / fatura oranı.
7. Alternatifi sına (Yeni kapasite gelir ve fiyat gücünü alır): açıklanan kapasite ve tarihleri.
8. Alternatifi sına (Alıcılar yatırım planlarını kısar): alıcıların sonraki yatırım planı.
9. Kurgu Alüminyum Corp. bağlantısını belgele; şu an varsayım.

---
_Kurallar: `opp-rules.draft-1` (öneri, onaylanmadı). Model çağrısı, gerçek veri ve portföy bilgisi yok._
