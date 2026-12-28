"""Turkish wording and the safe writing of text that came from outside (titles, quotes, names)."""

from __future__ import annotations

import re
import unicodedata

from shared.bulletin import check
from shared.radar import aliases, contract
from shared.radar.view import plain_url

COMMODITIES = {
    "copper": "Bakır", "aluminium": "Alüminyum", "alumina": "Alümina", "bauxite": "Boksit", "nickel": "Nikel", "zinc": "Çinko",
    "lead": "Kurşun", "tin": "Kalay", "gold": "Altın", "silver": "Gümüş", "platinum": "Platin", "palladium": "Paladyum",
    "iron ore": "Demir cevheri", "steel": "Çelik", "scrap": "Hurda", "crude oil": "Petrol", "natural gas": "Doğal gaz",
    "lng": "LNG", "gasoline": "Benzin", "diesel": "Dizel", "coal": "Kömür", "coking coal": "Koklaşabilir kömür",
    "uranium": "Uranyum", "lithium": "Lityum", "cobalt": "Kobalt", "graphite": "Grafit", "manganese": "Manganez",
    "chromium": "Krom", "molybdenum": "Molibden", "vanadium": "Vanadyum", "titanium": "Titanyum", "antimony": "Antimon",
    "tungsten": "Tungsten", "gallium": "Galyum", "germanium": "Germanyum", "silicon": "Silikon", "polysilicon": "Polisilikon",
    "boron": "Bor", "rare earths": "Nadir toprak", "electricity": "Elektrik", "hydrogen": "Hidrojen", "wheat": "Buğday",
    "corn": "Mısır", "soybeans": "Soya", "rice": "Pirinç", "sugar": "Şeker", "coffee": "Kahve", "cocoa": "Kakao",
    "cotton": "Pamuk", "palm oil": "Palm yağı", "rubber": "Kauçuk", "lumber": "Kereste", "cement": "Çimento",
    "fertilizer": "Gübre", "urea": "Üre", "potash": "Potas", "phosphate": "Fosfat", "ammonia": "Amonyak", "sulphur": "Kükürt",
}
SECTORS = {
    "energy": "Enerji", "materials": "Hammadde", "industrials": "Sanayi", "consumer-discretionary": "İsteğe bağlı tüketim",
    "consumer-staples": "Temel tüketim", "health-care": "Sağlık", "financials": "Finans",
    "information-technology": "Bilişim", "communication-services": "İletişim", "utilities": "Kamu hizmetleri",
    "real-estate": "Gayrimenkul",
}
MACRO = {"rates": "Faiz", "dollar": "Dolar", "inflation": "Enflasyon", "china_demand": "Çin talebi",
         "trade_policy": "Ticaret politikası"}
THEMES = {"ai_infrastructure": "Yapay zekâ altyapısı", "energy_storage": "Enerji depolama",
          "critical_minerals": "Kritik mineraller", "china_overcapacity": "Çin kapasite fazlası"}

ADVICE_HIDDEN = "(yatırım tavsiyesi içeren metin; kaynakta)"
_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_PUBLISHER_ORDER = re.compile(r"(?i)\b(?:al|sat|tut)\s+(?:tavsiyesi|önerisi|sinyali)\b|\bhedef fiyat\b")


def commodity(name: str) -> str:
    canonical = aliases.group("commodity", name)[0] or name
    return COMMODITIES.get(canonical.lower()) or clean(name, 30)         # an unlisted name is outside text


def clean(text: str | None, limit: int) -> str:
    """One line that cannot act as a command, a mention or a link in Telegram, and carries no trading advice."""
    text = "".join(c for c in str(text or "") if unicodedata.category(c) not in ("Cf", "Co") or c == "‍")
    text = " ".join("".join(" " if unicodedata.category(c) == "Cc" else c for c in text).split())
    if check.advice_problem(text) or _PUBLISHER_ORDER.search(text):
        return ADVICE_HIDDEN
    text = " ".join(_URL.sub("", text).split())
    text = re.sub(r"(?<![^\s(\"'])/(?=[A-Za-zÇĞİÖŞÜçğıöşü])", "∕", text)     # "/sell" would be tappable
    text = text.replace("@", "＠")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def link(url: str) -> str | None:
    """The address of a source, without its query; None when it is not a plain web address."""
    found = plain_url(url or "")
    return found if contract.URL.fullmatch(found) and len(found) <= 300 else None


def number(value: float, digits: int = 2) -> str:
    whole = f"{value:,.{digits}f}"
    return whole.replace(",", " ").replace(".", ",").replace(" ", ".")
