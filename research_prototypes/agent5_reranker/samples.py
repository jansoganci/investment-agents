"""Made-up Turkish market news for the test of the machine (docs/AGENT5_RERANKER_RUNTIME.md, "The test of the machine").

Nothing here was ever published; companies and numbers are invented. The same call gives the same texts. They stand for the size and the form of the real
candidates, not for their quality: a model that orders them well has proven only that it is wired up rightly."""

from __future__ import annotations

import random

from research_prototypes.agent5_reranker.texts import SIZE
from research_prototypes.agent5_reranker.worker.worker import window

COUNT, ALIKE = 265, 5                                          # as many as the real candidates; every ALIKE-th group below is one text under several names
QUESTION = "Çin'de kömür üretimi neden azaldı?"
COAL = ("Güvenlik denetimleri nedeniyle Çin'deki kömür madenlerinde üretime ara verildi.", "Şanşi eyaletinde su baskını sonrası on iki kömür ocağı kapatıldı.",
        "Pekin yönetimi aşırı üretimi önlemek için kömür ocaklarının çalışma günlerini düşürdü.", "İç Moğolistan'da işçi sağlığı kontrolleri kömür çıkarımını yavaşlattı.")
OTHER = ("ABD'de kahve tüketimi geçen yıl arttı.", "Altının onsu güne yatay başladı; yatırımcılar faiz kararını bekliyor.", "Brezilya'da soya hasadı yağış nedeniyle gecikti.",
         "Bakır stokları üç haftadır geriliyor, çelik talebi ise zayıf.", "Öğütülmüş buğday ihracatında yeni kota görüşülüyor.", "Avrupa'da doğal gaz depoları yüzde 71,4 dolu.",
         "Şirket, ikinci çeyrekte üretimini %3,6 artırdığını açıkladı.", "Gümüş ve platin fiyatları günü düşüşle kapattı.")
CODES = "XK{a}-{b}/Ğ{c}: 1.{b},{c} $/t; %{c},{a} ▲ "           # many tokens for few characters: the way to the limit of 512

# (question, related texts, unrelated texts): obvious to any reader
CHECKS = (
    (QUESTION, COAL[:2], OTHER[:3]),
    ("Kahve fiyatları neden yükseldi?", ("Brezilya'daki don olayı kahve rekoltesini düşürdü, fiyatlar yükseldi.",),
     ("Çin'de kömür madenleri denetleniyor.", "Merkez bankası politika faizini sabit tuttu.")),
    ("Bakır arzını ne tehdit ediyor?", ("Şili'deki bakır madeninde grev başladı, sevkiyat durdu.", "Peru'da yol kapatma eylemleri bakır konsantresi taşınmasını engelliyor."),
     ("Buğday ekim alanları genişledi.", "Otomobil satışları martta arttı.")),
    ("Türkiye'de enflasyon beklentisi nasıl değişti?", ("Ankete katılanların yıl sonu enflasyon beklentisi yüzde 24'ten 22'ye indi.",),
     ("Avustralya demir cevheri ihracatı rekor kırdı.", "Şeker pancarı alım fiyatı açıklandı.")),
    ("Petrol fiyatı neden geriledi?", ("Üretici ülkeler arzı artırma kararı aldı, petrolün varili yüzde 4 değer kaybetti.",),
     ("Alüminyum üreticileri yeni tesis kuruyor.", "Fındık rekoltesi tahminleri yenilendi.")))

# The publisher's own example for F, with its scores in fp16 (model card, read 2027-01-02). E's page shows an example but no numbers.
PUBLISHED = {"F": ("what is panda?", ("hi", "The giant panda (Ailuropoda melanoleuca), sometimes called a panda bear or simply panda, is a bear species endemic to China."),
                   (-8.1875, 5.26171875))}


def _pair(ref: str, title: str, text: str, mark: str) -> dict:
    """Cut as a real post is: one window around the matching part."""
    start = max(0, text.find(mark))
    end = start + len(mark) if mark in text else start
    a, b = window(text, start, end, SIZE)
    return {"ref": ref, "title": title, "body": text[a:b], "match": [start - a, end - a]}


def candidates() -> tuple[list[dict], list[list[str]]]:
    """(the pairs, the names under which the same text stands several times). The names say nothing about what a text is."""
    r = random.Random(7)
    made = []
    for n in range(COUNT):
        kind, coal = n % 7, r.choice(COAL)
        filler = lambda k: " ".join(r.choice(OTHER) for _ in range(k))                                                      # noqa: E731
        codes = lambda k: "".join(CODES.format(a=r.randint(10, 99), b=r.randint(100, 999), c=r.randint(1, 9)) for _ in range(k))         # noqa: E731
        title, text, mark = {
            0: lambda: ("Kömürde son durum", coal, coal),                                                                  # short and related
            1: lambda: ("Piyasalarda bugün", r.choice(OTHER), ""),                                                         # short and unrelated
            2: lambda: ("Emtia bülteni", f"{filler(25)} {coal}", coal),                                                    # a bulletin, the matter at its end
            3: lambda: ("Haftanın özeti", f"{filler(12)}\n\n{coal}\n\n{filler(12)}", coal),                                # several matters
            4: lambda: ("", filler(r.randint(1, 30)), ""),                                                                 # any length, no title
            5: lambda: ("Fiyat tablosu", f"{codes(30)}{coal} {codes(r.randint(1, 30))}", coal),                            # near the limit of tokens and over it
            6: lambda: ("Günün notu", "", ""),                                                                             # the title alone
        }[kind]()
        made.append((title, text, mark))
    alike = []
    for first in range(0, 7 * ALIKE, 7):                       # the same text at places far apart, so in other batches
        for again in (first + 70, first + 140):
            made[again] = made[first]
        alike.append([first, first + 70, first + 140])
    names = [f"c{n:04d}" for n in range(1, COUNT + 1)]
    r.shuffle(names)
    return [_pair(name, *one) for name, one in zip(names, made, strict=True)], [[names[n] for n in group] for group in alike]


def checks(key: str) -> tuple[list[dict], list[set[str]]]:
    """(what the worker is asked besides, the names of the related texts of each question). The publisher's example, if there is one, comes last."""
    asked, related = [], []
    for question, yes, no in CHECKS:
        texts = [*no, *yes]                                    # the related ones are not the first
        asked.append({"question": question, "pairs": [_pair(f"t{n}", "", text, "") for n, text in enumerate(texts, 1)]})
        related.append({f"t{n}" for n in range(len(no) + 1, len(texts) + 1)})
    if key in PUBLISHED:
        question, texts, _ = PUBLISHED[key]
        asked.append({"question": question, "pairs": [_pair(f"t{n}", "", text, "") for n, text in enumerate(texts, 1)]})
    return asked, related
