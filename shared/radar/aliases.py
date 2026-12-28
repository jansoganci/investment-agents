"""Does a Turkish post name the commodity, region or sector a model named in English? Whole words only, never a substring.

A word of the post matches a name when it is the name itself, the name before an apostrophe ("Çin'de"), or the name followed by
Turkish endings ("bakırda", "çeliğin"). "altında" is not gold and "borsada" is not boron. A name written with a capital (a
country) must be capitalised in the post, one written in capitals (ABD, LNG) must be in capitals. When unsure the answer is no:
the claim is then flagged, never silently passed. docs/RADAR_ENRICHMENT.md."""

from __future__ import annotations

import re
import unicodedata

# canonical English name → (other English names, matched as written) and (Turkish names, which may take endings)
COMMODITIES = {
    "copper": ((), ("bakır",)),
    "aluminium": (("aluminum",), ("alüminyum",)),
    "alumina": ((), ("alümina",)),
    "bauxite": ((), ("boksit",)),
    "nickel": ((), ("nikel",)),
    "zinc": ((), ("çinko",)),
    "lead": ((), ("kurşun",)),
    "tin": ((), ("kalay",)),
    "gold": ((), ("altın",)),
    "silver": ((), ("gümüş",)),
    "platinum": ((), ("platin",)),
    "palladium": ((), ("paladyum",)),
    "iron ore": ((), ("demir cevher",)),
    "steel": ((), ("çelik",)),
    "scrap": (("steel scrap",), ("hurda",)),
    "crude oil": (("oil", "crude", "petroleum", "brent", "brent crude", "wti"), ("petrol", "ham petrol", "brent")),
    "natural gas": (("gas",), ("doğal gaz", "doğalgaz", "gaz", "LNG")),
    "lng": (("liquefied natural gas",), ("LNG", "sıvılaştırılmış doğal gaz", "sıvılaştırılmış doğalgaz")),
    "gasoline": ((), ("benzin",)),
    "diesel": ((), ("dizel", "motorin")),
    "coal": (("thermal coal",), ("kömür",)),
    "coking coal": (("metallurgical coal",), ("koklaşabilir kömür", "kok kömür", "metalurjik kömür")),
    "uranium": ((), ("uranyum",)),
    "lithium": ((), ("lityum",)),
    "cobalt": ((), ("kobalt",)),
    "graphite": ((), ("grafit",)),
    "manganese": ((), ("manganez",)),
    "chromium": (("chrome",), ("krom",)),
    "molybdenum": ((), ("molibden",)),
    "vanadium": ((), ("vanadyum",)),
    "titanium": ((), ("titanyum",)),
    "antimony": ((), ("antimon",)),
    "tungsten": ((), ("tungsten", "volfram")),
    "gallium": ((), ("galyum",)),
    "germanium": ((), ("germanyum",)),
    "silicon": ((), ("silikon", "silisyum")),
    "polysilicon": ((), ("polisilikon",)),
    "boron": ((), ("bor", "boraks")),
    "rare earths": (("rare earth", "rare earth elements"), ("nadir toprak",)),
    "electricity": (("power",), ("elektrik",)),
    "hydrogen": ((), ("hidrojen",)),
    "wheat": ((), ("buğday",)),
    "corn": (("maize",), ("mısır",)),
    "soybeans": (("soybean", "soy"), ("soya",)),
    "rice": ((), ("pirinç",)),
    "sugar": ((), ("şeker",)),
    "coffee": ((), ("kahve",)),
    "cocoa": ((), ("kakao",)),
    "cotton": ((), ("pamuk",)),
    "palm oil": ((), ("palm yağ",)),
    "rubber": ((), ("kauçuk",)),
    "lumber": (("timber",), ("kereste",)),
    "cement": ((), ("çimento",)),
    "fertilizer": (("fertiliser", "fertilizers"), ("gübre",)),
    "urea": ((), ("üre",)),
    "potash": ((), ("potas",)),
    "phosphate": ((), ("fosfat",)),
    "ammonia": ((), ("amonyak",)),
    "sulphur": (("sulfur",), ("kükürt", "sülfür")),
}

REGIONS = {
    "china": ((), ("Çin",)),
    "united states": (("us", "usa", "america"), ("ABD", "Amerika", "Amerikan")),
    "europe": ((), ("Avrupa",)),
    "european union": (("eu",), ("AB", "Avrupa Birliği")),
    "russia": ((), ("Rusya", "Rus")),
    "ukraine": ((), ("Ukrayna",)),
    "india": ((), ("Hindistan", "Hint")),
    "japan": ((), ("Japonya", "Japon")),
    "south korea": (("korea",), ("Güney Kore",)),
    "indonesia": ((), ("Endonezya",)),
    "philippines": ((), ("Filipinler",)),
    "mongolia": ((), ("Moğolistan",)),
    "kazakhstan": ((), ("Kazakistan",)),
    "australia": ((), ("Avustralya",)),
    "canada": ((), ("Kanada",)),
    "mexico": ((), ("Meksika",)),
    "brazil": ((), ("Brezilya",)),
    "chile": ((), ("Şili",)),
    "peru": ((), ("Peru",)),
    "argentina": ((), ("Arjantin",)),
    "venezuela": ((), ("Venezuela", "Venezüella")),
    "panama": ((), ("Panama",)),
    "latin america": ((), ("Latin Amerika",)),
    "germany": ((), ("Almanya", "Alman")),
    "france": ((), ("Fransa", "Fransız")),
    "united kingdom": (("uk", "britain"), ("İngiltere", "İngiliz", "Britanya", "Birleşik Krallık")),
    "italy": ((), ("İtalya",)),
    "spain": ((), ("İspanya",)),
    "poland": ((), ("Polonya",)),
    "netherlands": ((), ("Hollanda",)),
    "norway": ((), ("Norveç",)),
    "serbia": ((), ("Sırbistan",)),
    "turkey": (("türkiye",), ("Türkiye", "Türk")),
    "middle east": ((), ("Orta Doğu", "Ortadoğu")),
    "gulf": (("persian gulf",), ("Körfez",)),
    "iran": ((), ("İran",)),
    "iraq": ((), ("Irak",)),
    "israel": ((), ("İsrail",)),
    "saudi arabia": ((), ("Suudi Arabistan", "Suudi")),
    "qatar": ((), ("Katar",)),
    "united arab emirates": (("uae",), ("BAE", "Birleşik Arap Emirlikleri")),
    "africa": ((), ("Afrika",)),
    "south africa": ((), ("Güney Afrika",)),
    "egypt": ((), ("Mısır",)),
    "guinea": ((), ("Gine",)),
    "zambia": ((), ("Zambiya",)),
    "democratic republic of the congo": (("congo", "dr congo", "drc"), ("Kongo",)),
    "asia": ((), ("Asya",)),
    "myanmar": ((), ("Myanmar",)),
}

SECTORS = {
    "energy": ((), ("enerji",)),
    "materials": ((), ("hammadde", "malzeme")),
    "mining": ((), ("madencilik", "maden")),
    "metals": (("metal",), ("metal",)),
    "industrials": (("industrial", "industry", "manufacturing"), ("sanayi", "imalat")),
    "utilities": ((), ("elektrik dağıtım", "enerji dağıtım", "kamu hizmet")),
    "information technology": (("technology", "tech"), ("teknoloji", "bilişim")),
    "semiconductors": (("semiconductor", "chips"), ("yarı iletken", "çip")),
    "financials": (("banks", "banking"), ("banka", "bankacılık", "finans")),
    "health care": (("healthcare",), ("sağlık",)),
    "consumer discretionary": ((), ("tüketim",)),
    "consumer staples": ((), ("gıda", "tüketim")),
    "communication services": (("telecom", "telecommunications"), ("iletişim", "telekom")),
    "real estate": ((), ("gayrimenkul", "emlak")),
    "automotive": (("autos",), ("otomotiv", "otomobil")),
    "defense": (("defence",), ("savunma",)),
    "construction": ((), ("inşaat",)),
    "shipping": ((), ("denizcilik", "nakliye", "armatör")),
    "aviation": (("airlines",), ("havacılık", "havayolu")),
    "chemicals": ((), ("kimya",)),
    "agriculture": ((), ("tarım",)),
    "steel": ((), ("çelik",)),
}

TABLES = {"commodity": COMMODITIES, "region": REGIONS, "sector": SECTORS}

# Turkish names whose endings make other words ("altında" = below, "boru" = pipe): only these exact forms count
ONLY_FORMS = {"altın": {"altın", "altının"}, "bor": {"bor", "borda", "bordan", "borlu"}, "üre": {"üre", "ürenin", "üreye"}}
NOT_AFTER = {"gaz": {"sera", "egzoz", "biber", "yaşartıcı"},           # "sera gazı" is not natural gas
             "amerika": {"latin", "güney", "orta"}, "amerikan": {"latin", "güney", "orta"},
             "oil": {"palm", "olive", "soybean"}}
NO_APOSTROPHE = {"mısır"}                                              # "Mısır'da" is Egypt, not corn

_ENDINGS = re.compile(r"(?:c[ıiuü]|ç[ıiuü])?(?:l[ıiuü](?:k|ğ)?|s[ıiuü]z)?(?:l[ae]r)?(?:s[ıiuü]|[ıiuü])?"
                      r"(?:n?[dt][ae]n?|n[ae]|y[ae]|[ae]|n?[ıiuü]n|y?[ıiuü]|n[ıiuü]|y?l[ae])?(?:ki)?(?:[dt][ıiuü]r)?")
_DERIVED = re.compile(r"(?:l[ıiuü](?:k|ğ)?|c[ae])(?:l[ae]r)?(?:s[ıiuü]|[ıiuü])?(?:n?[dt][ae]n?|n?[ıiuü]n|[ae]|y[ae])?(?:ki)?")
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")
_SOFT = {"k": "ğ", "p": "b", "ç": "c", "t": "d"}
_VOWELS = "aeıioöuü"


def lower_tr(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKC", text or "").replace("’", "'").replace("‘", "'").replace("ʼ", "'").replace("`", "'")
    return _WORD.findall(plain)


def _word_matches(name: str, word: str, *, english: bool) -> bool:
    """Is `word` of a post the one-word `name` (as written in the tables) or a form of it?"""
    stem, apostrophe, _ = word.partition("'")
    if len(name) > 1 and name.isupper() and not stem.isupper():
        return False
    if name[0].isupper() and not stem[0].isupper():
        return False
    wanted, got = lower_tr(name), lower_tr(stem)
    if apostrophe and name in NO_APOSTROPHE:
        return False
    if english:                                   # an English name takes no Turkish ending without an apostrophe
        return got == wanted or stem.lower() == name.lower()
    if apostrophe or got == wanted:
        return got == wanted
    if wanted in ONLY_FORMS:
        return got in ONLY_FORMS[wanted]
    endings = _DERIVED if name[0].isupper() else _ENDINGS      # a proper noun takes its case endings after an apostrophe
    if got.startswith(wanted):
        return bool(endings.fullmatch(got[len(wanted):]))
    soft = _SOFT.get(wanted[-1])
    if soft and len(wanted) >= 4 and got.startswith(wanted[:-1] + soft):
        rest = got[len(wanted):]
        return bool(rest) and rest[0] in _VOWELS and bool(endings.fullmatch(rest))
    return False


def _phrase_in(name: str, found: list[str], *, english: bool) -> bool:
    parts = name.split()
    if not parts:
        return False
    for start in range(len(found) - len(parts) + 1):
        window = found[start:start + len(parts)]
        if not all(_word_matches(p, w, english=english) if i == len(parts) - 1
                   else lower_tr(w) == lower_tr(p) for i, (p, w) in enumerate(zip(parts, window))):
            continue
        if start and lower_tr(found[start - 1]) in NOT_AFTER.get(lower_tr(parts[0]), ()):
            continue
        return True
    return False


def group(kind: str, name: str) -> tuple[str | None, set[str]]:
    """(the canonical English name, every English name of it) for what a model or a tag calls something, or (None, {name})."""
    wanted = " ".join(name.split()).lower()
    for canonical, (english, turkish) in TABLES.get(kind, {}).items():
        if wanted == canonical or wanted in english or lower_tr(name) in {lower_tr(t) for t in turkish if kind == "region"}:
            return canonical, {canonical, *english}
    return None, {wanted}


def mentions(kind: str, name: str, found: list[str], extra: set[str] = frozenset()) -> bool:
    """Do the words of a post name it? `extra` = the confirmed tags that stand for it (Turkish names)."""
    canonical, english = group(kind, name)
    turkish = set(extra)
    if canonical:
        turkish |= set(TABLES[kind][canonical][1])
    elif name:
        turkish.add(name)
    return (any(_phrase_in(n, found, english=True) for n in english)
            or any(_phrase_in(n, found, english=False) for n in turkish))
