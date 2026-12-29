"""What the Turkish words of a quoted passage say, against what the model made of it. No model here. It only flags: a claim
is never rejected or rewritten for its wording, and the passage stays stored as it was.

    change_word_mismatch     the verb moves the other way (or says "flat")
    change_negated           the verb is negated ("üretim durmadı", "yükselmedi")
    effect_change_mismatch   the model's own `effect` and `change` contradict each other
    forecast_wording         said to have happened, but worded as expected or future
    allegation_wording       said as fact, but worded as a claim or a rumour
    capacity_wording         the passage is about capacity, not about a measured volume"""

from __future__ import annotations

import re

from shared.radar import aliases

# these say the model's direction or effect is contradicted: such a claim gives no impact (impacts.py)
CONTRADICTED = {"change_word_mismatch", "change_negated", "effect_change_mismatch"}

_RISE = re.compile(r"\b(?:yüksel(?!t?ik\b)\w*|art(?:tı|ış|ar|an|ıy|ır|tır|acak|mış|makta|ma|mıy)\w*|sıçra\w*|tırman\w*|"
                   r"değer kazan\w*)")
_FALL = re.compile(r"\b(?:düş(?!ün|ük|man)\w*|gerile\w*|gerili[y]\w*|azal\w*|daral\w*|çök(?:tü|üş)\w*|değer kaybet\w*)")
_FLAT = re.compile(r"\b(?:yatay|sabit kal\w*|değişme(?:di|miş)\w*|değişiklik (?:olmadı|yok))")
_NOT = re.compile(r"(?:m[ae](?:d[ıiuü]|m[ıiuü]ş|z\b|y[ae]c[ae][kğ])|m[ıiuü]yor)")
_NOT_STOPPED = re.compile(r"\b(?:(?:durdurma|durdurulma|durma|etkilenme|aksama)(?:d[ıiuü]|m[ıiuü]ş|z\b|y[ae]c[ae][kğ])\w*|"
                          r"(?:etkilenmiyor|durmuyor|durdurulmuyor)\w*|kesinti (?:yok|olmadı|yaşanmadı))")

METRIC_WORDS = {"price": r"fiyat", "supply_volume": r"üretim|arz|ihracat|sevkiyat", "demand_volume": r"talep|talebi|tüketim|ithalat",
                 "inventory": r"stok", "input_cost": r"maliyet", "selling_price": r"fiyat", "margin": r"marj",
                 "revenue": r"gelir|satış|ciro", "capex": r"yatırım"}
_EFFECT_METRIC = {"supply": "supply_volume", "demand": "demand_volume", "inventory": "inventory", "input_cost": "input_cost",
                  "selling_price": "selling_price", "capex": "capex"}

_FORECAST = re.compile(r"\b(?:bekleniyor|beklenmekte\w*|olasılı\w*|beklentisi(?:yle)?\b|öngör(?:ülüyor|üyor|üldü|dü)\w*|"
                       r"tahmin (?:ediliyor|ediyor|edildi|etti)\w*|olabil\w*|\w+[ae]bil(?:ir|ecek|eceğ)\w*|olası\b|muhtemel\w*|"
                       r"tehdit\w*|riski?\b|risk altında|endişe\w*|kaygı\w*)")
# "koklaşabilir kömür", "yenilenebilir enerji": an adjective that ends like "may" says nothing about the future. Only these pairs
# of adjective and noun are known as one; the same word anywhere else ("anlaşma yenilenebilir", "kullanılabilir ve …") is "may".
_COMMODITY = "|".join(re.escape(name) for _, turkish in aliases.COMMODITIES.values() for name in turkish)
_ADJECTIVE = re.compile(
    r"\b(?:koklaşabilir(?= kömür)|yenilenebilir(?= (?:enerji|elektrik|kaynak|güç\b|gücü|yakıt))|"
    r"sürdürülebilir(?= (?:havacılık|yakıt|enerji|tarım|büyüme|kalkınma))|"
    rf"kullanılabilir(?= (?:(?:{_COMMODITY}) )?(?:stok|rezerv))|yenilebilir(?= yağ(?!m|ış))|ekilebilir(?= (?:arazi|alan|toprak))|"
    r"yenilenebilirler(?:in|i|e|de|den|deki)\b|(?:yenilen|sürdürül)ebilirli[kğ]\w*|kullanılabilirli[kğ]\w*)")
_FUTURE = re.compile(r"\b(?!gelecek (?:yıl|ay|hafta|dönem|çeyrek))(?!yiyecek|içecek|alacak)\w{2,}[ae](?:cak|cek|cağ|ceğ)\w*")
_ALLEGATION = re.compile(r"\b(?:iddia(?!l[ıi])\w*|öne sür\w*|söylenti\w*|doğrulanma(?:dı|mış)\w*)")
_CAPACITY = re.compile(r"\b(?:kapasite\w*|(?:mega|giga)vat(?!\s?saat)\w*)|\b\d[\d.,]*\s?(?:mw|gw)\b")

# A seen price move is judged by the words of the move itself: "faiz indirimi beklentisiyle yükseldi" was seen, "yükselecek"
# was not. A clause that also reports the move as done ("yükseldi, sürmesi bekleniyor" about the same asset) keeps it seen.
_MOVE = r"(?:yüksel|art|düş|gerile|azal|çık|in|toparlan|tırman|sıçra|zayıfla|güçlen|kazan|kaybed|sür|sürdür)"
_AHEAD = re.compile(rf"\b{_MOVE}y?(?:[ae]c[ae][kğ]|[ae]bil)\w*|\bdevam ed(?:ecek|eceğ|ebil)\w*|"
                    r"\b(?:bekleniyor|beklenmekte|tahmin ed|öngör(?:ülüyor|üyor)|olabil)\w*")
_DONE = re.compile(r"\b(?:(?:yüksel|art|düş|gerile|azal|çık|in|toparlan|tırman|sıçra|zayıfla|güçlen|kazan|kaybet|kapat|kapan|kır)"
                   r"(?:[dt][ıiuü]|m[ıiuü]ş)(?:l[ae]r)?|(?:yüksel|art|düş|geril|azal|çık|in|toparlan|tırman|sıçr|zayıfl|güçlen|"
                   r"kazan|kaybed)[ıiuü]yor)\b")
_WAY = {"up": re.compile(r"\b(?:yüksel|art(?!ık)|tırman|sıçr|güçlen|kazan|çık|toparlan)"),
        "down": re.compile(r"\b(?:düş(?!ün|ük|man)|geril|azal|zayıfl|kaybe[dt]|in(?=di|iyor|ecek|ebil|miş))")}

_SENTENCE = re.compile(r"[;!?]|\.\s")                      # nothing is carried across these
_SPLIT = re.compile(r"(?:,\s|\s(?:ancak|ama|fakat|oysa|buna karşın|ve)\s|(?<=ken)\s)")
_LIST_ITEM = 3               # a part this short with no movement word is an item of a list, not a clause of its own


def _verbs(part: str) -> tuple[bool, bool, bool]:
    return bool(_RISE.search(part)), bool(_FALL.search(part)), bool(_FLAT.search(part))


def clauses(quote: str) -> list[str]:
    """The passage cut into clauses. The short items of a list ("bakır, çinko ve nikel geriledi") stay with the verb that
    follows them."""
    out = []
    for sentence in _SENTENCE.split(aliases.lower_tr(quote)):
        held = ""
        for part in _SPLIT.split(sentence):
            held = f"{held} {part}".strip()
            if any(_verbs(held)) or len(part.split()) > _LIST_ITEM:
                out.append(held)
                held = ""
        if held:
            out.append(held)
    return out


def _about(claim: dict, parts: list[str]) -> tuple[list[str], list[str]]:
    """(the parts that name one of the claim's subjects, the parts that name its metric)."""
    subjects = [s for s in claim.get("subjects") or [] if s["type"] in aliases.TABLES]
    subjects = [s for s in subjects if s["type"] == "commodity"] or subjects       # "Çin'de bakır": the copper, not China
    named = [p for p in parts if any(aliases.mentions(s["type"], s["name"], aliases.words(p)) for s in subjects)]
    pattern = METRIC_WORDS.get(claim.get("metric"))
    measured = [p for p in parts if pattern and re.search(rf"\b(?:{pattern})", p)]
    return named, measured


def _relevant(claim: dict) -> list[str]:
    """The parts the claim's movement is read in. A seen move: those naming the subject, else the whole passage. A driver or a
    statement: only those naming its metric, since a passage often moves something else ("arz kesintisiyle fiyat yükseldi")."""
    parts = clauses(claim.get("quote") or "")
    named, measured = _about(claim, parts)
    if claim.get("kind") == "observation":
        return named or parts
    return [p for p in measured if p in named] or measured


def _moves(parts: list[str], pattern) -> tuple[bool, bool]:
    """(is there such a movement, is there a negated one) in the parts."""
    plain = negated = False
    for part in parts:
        for match in pattern.finditer(part):
            tail = part[match.end():]
            if _NOT.search(match.group(0)) or re.match(r"\s+değil", tail):
                negated = True
            else:
                plain = True
    return plain, negated


def movement_problem(claim: dict) -> str | None:
    change, effect = claim.get("change"), claim.get("effect") or "none"
    family, _, way = effect.rpartition("_")
    if (_EFFECT_METRIC.get(family) == claim.get("metric") and change in ("up", "down") and way in ("up", "down")
            and way != change):
        return "effect_change_mismatch"
    if claim.get("kind") == "opinion":
        return None
    quote = aliases.lower_tr(claim.get("quote") or "")
    if family in ("supply", "demand") and way == "down" and _NOT_STOPPED.search(quote):
        return "change_negated"
    if change not in ("up", "down"):
        return None
    parts = _relevant(claim)
    rise, no_rise = _moves(parts, _RISE)
    fall, no_fall = _moves(parts, _FALL)
    same, not_same, other = (rise, no_rise, fall) if change == "up" else (fall, no_fall, rise)
    if same:
        return None
    if not_same:
        return "change_negated"
    flat = any(_FLAT.search(p) for p in parts)
    return "change_word_mismatch" if other or flat else None


def _own_clauses(claim: dict) -> list[str]:
    """The clauses that speak of this claim's move: those naming its subject, else all that speak of a move; among them
    those going the claimed way. In "nikel düştü, bakır yükselecek" the nickel's fall says nothing about the copper."""
    parts = clauses(claim.get("quote") or "")
    speaking = [p for p in parts if _AHEAD.search(p) or _DONE.search(p)]
    named = _about(claim, parts)[0]
    own = [p for p in speaking if p in named] or speaking
    way = _WAY.get(claim.get("change"))
    return [p for p in own if way and way.search(p)] or own


def observed_wording(claim: dict) -> list[str]:
    """`forecast_wording` / `allegation_wording` of a price observation said as fact; nothing for any other claim."""
    if claim.get("kind") != "observation" or claim.get("metric") != "price" or claim.get("attribution") != "fact":
        return []
    quote = aliases.lower_tr(claim.get("quote") or "")
    out = []
    own = _own_clauses(claim)
    if any(map(_AHEAD.search, own)) and not any(map(_DONE.search, own)):
        out.append("forecast_wording")
    if _ALLEGATION.search(quote):
        out.append("allegation_wording")
    return out


def reasons(claim: dict) -> list[str]:
    """Every wording reason of a claim, from its quote."""
    out = []
    problem = movement_problem(claim)
    if problem:
        out.append(problem)
    if claim.get("kind") in ("observation", "opinion"):
        return out + observed_wording(claim)
    parts = clauses(claim.get("quote") or "")
    named, measured = _about(claim, parts)
    if claim.get("attribution") == "fact" and claim.get("state") == "happened":
        chosen = measured or named or parts
        # each adjective is blanked where it stands, in the whole passage: a clause no longer shows the comma after a word. One word
        # for one word, so the clauses are cut at the same places
        blanked = clauses(_ADJECTIVE.sub("_", aliases.lower_tr(claim.get("quote") or "")))
        text = " ".join(bare for part, bare in zip(parts, blanked, strict=True) if part in chosen)
        if _FORECAST.search(text) or _FUTURE.search(text):
            out.append("forecast_wording")
    if claim.get("attribution") == "fact" and _ALLEGATION.search(aliases.lower_tr(claim.get("quote") or "")):
        out.append("allegation_wording")
    if claim.get("metric") in ("supply_volume", "demand_volume") and _CAPACITY.search(aliases.lower_tr(claim.get("quote") or "")):
        out.append("capacity_wording")
    return out
