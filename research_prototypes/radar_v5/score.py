"""How good are the records? Measured only against facts labelled beforehand from the post, never against the number of fields.

Every filled field of a label is a fact (a list gives one per item). What an answer did with it is one of:

    correct    in the post, and recorded right
    missed     in the post, not recorded
    wrong      in the post, recorded differently
    invented   not in the post (by the label), recorded anyway
    repeated   right, but stored a second time in another record
    guessed    unclear in the post, recorded as if it were certain
    kept       unclear in the post, and marked `uncertain`
    lost       unclear in the post, left out without a mark

    precision = correct / (correct + wrong + invented + repeated + guessed)      of what was recorded, how much is right
    recall    = correct / (correct + wrong + missed)                             of what the post says, how much was recorded

What is empty in the label and in the answer is in no rate, neither a field nor a part of one (the currency of a number): two empty
places are not an agreement. The same goes for `other`, which says that the lists have no name for it. A rate without any fact is
None, not 100%. Whether unclear things were kept unclear has a measure of its own and is in none of the others. Usable answers
(the technical side) are counted apart from the content."""

from __future__ import annotations

import re
from collections import Counter

from research_prototypes.radar_v5 import check, metrics, schema
from shared.bulletin import check as figures
from shared.radar import aliases

OUTCOMES = ("correct", "missed", "wrong", "invented", "repeated", "guessed", "kept", "lost")
NOT_A_FACT = ("event", "what", "evidence", "uncertain")    # evidence and uncertain are measured on their own; `what` is read by a person
SCALARS = ("category", "metric", "movement", "status", "sector", "facility", "market", "start_date", "end_date", "compared", "stated_cause")
ENOUGH = 4                                                 # how alike two records must be to be about the same development
_LEGAL = {"inc", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "llc", "sa", "ag", "se", "nv", "group", "holding",
          "aş", "as", "şti", "a", "ş", "s"}
_UNITS = {"%": "percent", "yüzde": "percent", "pct": "percent", "ton": "tonne", "tons": "tonne", "tonnes": "tonne", "mt": "tonne",
          "varil": "barrel", "barrels": "barrel", "ons": "ounce", "ounces": "ounce", "bp": "basis point", "bps": "basis point",
          "baz puan": "basis point", "basis points": "basis point", "gün": "day", "days": "day", "ay": "month", "months": "month",
          "yıl": "year", "years": "year", "adet": "piece", "pound": "lb", "pounds": "lb", "libre": "lb"}
_MONEY = {"dolar": "USD", "doları": "USD", "dollar": "USD", "dollars": "USD", "$": "USD", "usd": "USD", "euro": "EUR", "euros": "EUR",
          "avro": "EUR", "€": "EUR", "eur": "EUR", "tl": "TRY", "lira": "TRY", "try": "TRY", "₺": "TRY", "yuan": "CNY", "cny": "CNY",
          "renminbi": "CNY", "sterlin": "GBP", "£": "GBP", "gbp": "GBP", "yen": "JPY", "jpy": "JPY"}


class LabelError(ValueError):
    """A label that cannot be used; the message says where."""


# --- are two values the same? A label may give several accepted forms: "Kurgu Bakır|Kurgu Copper" ------------------------------

def _forms(value: str) -> list[str]:
    return [f.strip() for f in value.split("|") if f.strip()]


def _bag(text: str) -> frozenset:
    return frozenset(aliases.lower_tr(w.partition("'")[0]) for w in aliases.words(text))


def _words_agree(gold: str, got: str) -> bool:
    """One says the other: "Örnek" and "Örnek madeni"."""
    b = _bag(got)
    return any(a and b and (a <= b or b <= a) for a in map(_bag, _forms(gold)))


def _cause_agrees(gold: str, got: str) -> bool:
    b = _bag(got)
    return any(a and b and (a <= b or b <= a or len(a & b) / len(a | b) >= 0.5) for a in map(_bag, _forms(gold)))


def _company(gold: dict, got: dict) -> bool:
    core = lambda t: (_bag(t) - _LEGAL) or _bag(t)                                              # noqa: E731
    return any(core(g) == core(name) for g in _forms(gold["name"]) for name in (got["name"], got.get("mention") or ""))


def _named(kind: str):
    def same(gold: str, got: str) -> bool:
        key = lambda n: aliases.group(kind, n)[0] or aliases.lower_tr(" ".join(n.split()))      # noqa: E731
        return key(got) in map(key, _forms(gold))
    return same


def _amounts(n: dict) -> list:
    return figures.facts(f"{n['value']} {n.get('unit') or ''}")


def _same_amount(gold: dict, got: dict) -> bool:
    """120 bin = 120,000 = "120" with the unit "bin ton"."""
    a, b = _amounts(gold), _amounts(got)
    if not a or not b:
        return check.plain(gold["value"]) == check.plain(got["value"])
    values = lambda f: {round(v * 10 ** f.scale, 6) for v in f.values}                          # noqa: E731
    return len(a) == len(b) and all(values(x) & values(y) and not (x.sign and y.sign and x.sign != y.sign) for x, y in zip(a, b))


def _unit(n: dict) -> tuple[frozenset, str | None]:
    """(what is counted, the currency). "bin dolar/ton" → ({tonne}, USD): scale words belong to the amount."""
    text = aliases.lower_tr(n.get("unit") or "").replace(" per ", "/")
    if "%" in n["value"] or "yüzde" in aliases.lower_tr(n["value"]):
        text += "/%"
    kinds, money = set(), n.get("currency")
    money = _MONEY.get(aliases.lower_tr(money).strip(), money.strip().upper()) if money else None
    for part in text.split("/"):
        words = [w for w in part.split() if w not in figures.SCALE_WORDS]
        money = money or next((_MONEY[w] for w in words if w in _MONEY), None)
        rest = " ".join(w for w in words if w not in _MONEY)
        if rest:
            kinds.add(_UNITS.get(rest, rest))
    return frozenset(kinds), money or next((_MONEY[c] for c in n["value"] if c in _MONEY), None)


# what stands with an amount; None = nothing does
NUMBER_PARTS = {"unit": lambda n: _unit(n)[0] or None, "currency": lambda n: _unit(n)[1],
                "means": lambda n: None if n["means"] == "other" else n["means"]}


def _qualifier(n: dict) -> str | None:
    """"more than", "about"…; an exact number has none, so two exact ones are no success. Reported beside the other parts and in no
    rate of the whole, which stays comparable with the first trial."""
    return None if n.get("qualifier") in (None, "exact") else n["qualifier"]


REPORTED_PARTS = {**NUMBER_PARTS, "qualifier": _qualifier}


def _number(gold: dict, got: dict) -> bool:
    return _same_amount(gold, got) and all(part(gold) == part(got) for part in NUMBER_PARTS.values())


def _compared(gold: dict, got: dict) -> bool:
    """Two times "other" agree only when the words do."""
    return gold["to"] == got["to"] and (gold["to"] != "other" or _words_agree(gold.get("words") or "", got["words"]))


def outcome_of(gold, got, same=None) -> str | None:
    """One fact of the label against the answer's. None when neither has it: nothing to measure."""
    if gold is None or got is None:
        return None if gold is got else "invented" if gold is None else "missed"
    return "correct" if (same(gold, got) if same else gold == got) else "wrong"


SAME = {"facility": _words_agree, "market": _words_agree, "stated_cause": _cause_agrees, "compared": _compared}
# list field → (are two items the same?, which other items are the likely mix-up?, the facts inside an item)
LISTS = {
    "commodities": (lambda a, b: _named("commodity")(a["name"], b["name"]), None, ("product",)),
    "companies": (_company, None, ()),
    "places": (_named("region"), None, ()),
    "numbers": (_number, _same_amount, ("period",)),
}


# --- labels ----------------------------------------------------------------------------------------------------------------

def _tidy(record: dict) -> dict:
    """A record in one form: `other` as a measure or a category and `unclear` as a status are honest non-answers, not values."""
    r = {**schema.blank(), "what": None, **record}
    r["subject"] = r["category"]                           # only to find the record's label again
    if r["category"] == "other":
        r["category"] = None
    marks = set(r["uncertain"])
    if r["metric"] == metrics.OTHER:
        r["metric"] = None
    if r["status"] == "unclear":
        r["status"], marks = None, marks | {"status"}
    source = r["source"] if r["source"] and r["source"].get("name") else None
    return {**r, "uncertain": marks, "source": source, **{f: r[f] or None for f in SCALARS}}


def check_labels(labels: dict, posts: dict) -> None:
    """labels: article id → list of records. Only what the post says is written; everything left out means "not in the post"."""
    enums = {f: s["enum"] if "enum" in s else s["anyOf"][0]["enum"] for f, s in schema.RECORD["properties"].items()
             if "enum" in s or "enum" in (s.get("anyOf") or [{}])[0]}
    for article, records in labels.items():
        if article not in posts:
            raise LabelError(f"post {article} is labelled but not given")
        text = f"{posts[article]['title']}\n{posts[article]['text']}"
        for i, r in enumerate(records):
            where = f"post {article}, record {i + 1}"
            if strange := set(r) - set(schema.FIELDS):
                raise LabelError(f"{where}: no such field {sorted(strange)}")
            if missing := {"category", "status", "evidence"} - set(r):
                raise LabelError(f"{where}: {sorted(missing)} must be given")
            for field, allowed in enums.items():
                if r.get(field) is not None and r[field] not in allowed:
                    raise LabelError(f"{where}: {field} cannot be {r[field]!r}")
            if bad := set(r.get("uncertain", ())) - set(schema.CAN_BE_UNCERTAIN):
                raise LabelError(f"{where}: {sorted(bad)} cannot be uncertain")
            if r.get("compared") and r["compared"].get("to") not in schema.COMPARED:
                raise LabelError(f"{where}: compared.to is not in the list")
            if r.get("compared") and r["compared"]["to"] == "other" and not r["compared"].get("words"):
                raise LabelError(f"{where}: compared.to other needs `words`")
            for n in r.get("numbers") or ():
                if not isinstance(n.get("value"), str) or n.get("means") not in schema.MEANS:
                    raise LabelError(f"{where}: a number needs `value` as text and a known `means`")
                if n.get("qualifier", "exact") not in schema.QUALIFIER:
                    raise LabelError(f"{where}: qualifier cannot be {n['qualifier']!r}")
            if any(not isinstance(x, dict) or not x.get("name") for f in ("companies", "commodities") for x in r.get(f) or ()):
                raise LabelError(f"{where}: a company or commodity needs `name`")
            if not r["evidence"] or not all(check.is_in(q, text, whole=True) for q in r["evidence"]):
                raise LabelError(f"{where}: its evidence is not in the post word for word")
            if gone := [n["value"] for n in r.get("numbers") or () if figures.missing_in_sources(f"{n['value']} {n.get('unit') or ''}", r["evidence"])]:
                raise LabelError(f"{where}: {gone} is not in its evidence")


# --- one record against its label --------------------------------------------------------------------------------------------

def _overlap(a: list[str], b: list[str]) -> float:
    """The share of the shorter evidence that both have, in words."""
    x, y = Counter(aliases.words(check.plain(" ".join(a)))), Counter(aliases.words(check.plain(" ".join(b))))
    return sum((x & y).values()) / min(sum(x.values()), sum(y.values())) if x and y else 0.0


def alike(gold: dict, got: dict) -> float:
    """How surely two records are about the same development; 0 = not, whatever else agrees."""
    def shared(field, same):
        return sum(any(same(a, b) for b in got[field]) for a in gold[field])
    ties = 3 * shared("numbers", _same_amount) + 2 * shared("companies", _company) + 2 * shared("commodities", LISTS["commodities"][0])
    ties += 3 * (_overlap(gold["evidence"], got["evidence"]) >= 0.5)
    ties += 2 * bool(gold["facility"] and got["facility"] and _words_agree(gold["facility"], got["facility"]))
    if not ties:
        return 0
    same = lambda f: gold[f] is not None and gold[f] == got[f]                                  # noqa: E731
    total = ties + 2 * same("metric") + same("subject") + same("movement") + 0.5 * same("status") + shared("places", _named("region"))
    return total if total >= ENOUGH else 0


def pair(gold: list[dict], got: list[dict]) -> dict[int, int]:
    """label → record, the pairing with the highest total likeness (Hungarian method), whatever the order of the records."""
    size = max(len(gold), len(got))
    if not gold or not got:
        return {}
    gain = [[alike(gold[i], got[j]) if i < len(gold) and j < len(got) else 0 for j in range(size)] for i in range(size)]
    u, v, owner, way = [0.0] * (size + 1), [0.0] * (size + 1), [0] * (size + 1), [0] * (size + 1)
    for i in range(1, size + 1):
        owner[0], j0, least, used = i, 0, [float("inf")] * (size + 1), [False] * (size + 1)
        while owner[j0]:
            used[j0], i0, delta, j1 = True, owner[j0], float("inf"), 0
            for j in range(1, size + 1):
                if not used[j]:
                    if (cost := -gain[i0 - 1][j - 1] - u[i0] - v[j]) < least[j]:
                        least[j], way[j] = cost, j0
                    if least[j] < delta:
                        delta, j1 = least[j], j
            for j in range(size + 1):
                if used[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    least[j] -= delta
            j0 = j1
        while j0:
            owner[j0], j0 = owner[way[j0]], way[j0]
    return {owner[j] - 1: j - 1 for j in range(1, size + 1) if owner[j] <= len(gold) and j <= len(got) and gain[owner[j] - 1][j - 1]}


def judge(gold: dict, got: dict) -> list[tuple]:
    """[(field, outcome, the label's value, the answer's value)] of two tidy records. Empty on both sides gives nothing."""
    out = []

    def one(field, a, b, same=None):
        if outcome := outcome_of(a, b, same):
            out.append((field, outcome, a, b))

    for field in SCALARS:
        one(field, gold[field], got[field], SAME.get(field))
    a, b = gold["source"] or {}, got["source"] or {}
    for key in ("name", "person", "via"):
        one("source" if key == "name" else f"source.{key}", a.get(key) or None, b.get(key) or None, _words_agree)
    for field, (same, mixed_up, inside) in LISTS.items():
        left, right, pairs = list(gold[field]), list(got[field]), []
        for test in filter(None, (same, mixed_up)):        # first the equal ones, then the likely mix-ups, then what is left over
            for x in list(left):
                if (y := next((y for y in right if test(x, y)), None)) is not None:
                    pairs.append((x, y))
                    left.remove(x)
                    right.remove(y)
        while left or right:
            pairs.append((left.pop(0) if left else None, right.pop(0) if right else None))
        for x, y in pairs:
            one(field, x, y, same)
            for key in inside:
                one(f"{field}.{key}", (x or {}).get(key) or None, (y or {}).get(key) or None, _words_agree)
    # what the post leaves unclear
    marked, settled = got["uncertain"], []
    for field, outcome, x, y in out:
        name = field.partition(".")[0]
        if name in gold["uncertain"] and outcome == "invented":
            outcome = None if name in marked else "guessed"
        if outcome:
            settled.append((field, outcome, x, y))
    for name in sorted(gold["uncertain"]):
        if name in marked:
            settled.append((name, "kept", "unclear", got[name]))
        elif not any(f.partition(".")[0] == name and o == "guessed" for f, o, _, _ in settled):
            settled.append((name, "lost", "unclear", None))
    return settled


# --- a whole trial ----------------------------------------------------------------------------------------------------------

def rate(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def rates(count: Counter) -> dict:
    recorded = sum(count[k] for k in ("correct", "wrong", "invented", "repeated", "guessed"))
    said = sum(count[k] for k in ("correct", "wrong", "missed"))
    return {**{k: count[k] for k in OUTCOMES}, "in_posts": said, "recorded": recorded, "precision": rate(count["correct"], recorded),
            "recall": rate(count["correct"], said), "invented_share": rate(count["invented"], recorded)}


def score(posts: dict, labels: dict, answers: dict, broken: dict | None = None, only: set | None = None) -> dict:
    """posts: id → post. labels: id → label records. answers: id → records of a usable answer. broken: id → why it is not usable.
    `only`: measure the content on these posts (to compare two trials on the same ones)."""
    check_labels(labels, posts)
    broken = broken or {}
    if (unknown := set(answers) | set(broken)) != set(labels) or set(answers) & set(broken):
        raise LabelError(f"every labelled post needs one answer or one reason: {sorted(unknown ^ set(labels) or set(answers) & set(broken))}")
    total, unread, by_field, details = Counter(), Counter(), {}, []
    records, status, confused, parts = Counter(), Counter(), Counter(), {k: Counter() for k in ("value", *REPORTED_PARTS)}
    unclear, needless = {}, 0
    evidence, found_by_code, forced, empty = Counter(), [], 0, 0
    for article in sorted(labels):
        gold = [_tidy(r) for r in labels[article]]
        if only is not None and article not in only:
            continue
        if article in broken:
            unread.update(o for g in gold for _, o, _, _ in judge(g, _nothing()))
            continue
        raw = answers[article]
        got = [_tidy(r) for r in raw]
        pairs = pair(gold, got)
        judged = [(i, judge(g, got[pairs[i]] if i in pairs else _nothing())) for i, g in enumerate(gold)]
        spare = [r for j, r in enumerate(got) if j not in pairs.values()]
        for r in spare:                                    # the same development a second time, or something the post does not say
            twin = max(gold, key=lambda g: alike(g, r), default=None)
            again = judge(twin, r) if twin and alike(twin, r) else judge(_nothing(), r)
            judged.append((None, [(f, "repeated" if o == "correct" else "invented", a, b) for f, o, a, b in again
                                  if o not in ("missed", "lost", "kept")]))
            records["repeated" if twin and alike(twin, r) else "extra"] += 1
        records.update(labelled=len(gold), found=len(pairs))
        for i, outcomes in judged:
            for field, outcome, a, b in outcomes:
                total[outcome] += 1
                by_field.setdefault(field, Counter())[outcome] += 1
                if outcome in ("kept", "guessed", "lost"):
                    unclear.setdefault(field.partition(".")[0], Counter())[outcome] += 1
                elif field == "numbers" and (i is not None or a is None):  # a labelled number is counted once, not again in a repeated record
                    parts["value"][outcome_of(a, b, _same_amount)] += 1
                    if a and b and _same_amount(a, b):     # the other parts only where the amount is right
                        for name, part in REPORTED_PARTS.items():
                            parts[name][outcome_of(part(a), part(b))] += 1
                if outcome not in ("correct", "kept"):
                    details.append({"article": article, "label": None if i is None else i + 1, "field": field, "outcome": outcome, "in_post": a, "recorded": b})
        for i, j in pairs.items():
            g, r = gold[i], got[j]
            empty += sum(not g[f] and not r[f] and f not in g["uncertain"] for f in schema.FIELDS if f not in NOT_A_FACT)
            forced += g["metric"] is None and "metric" not in g["uncertain"] and r["metric"] is not None
            needless += len(r["uncertain"] - g["uncertain"])
            if g["status"]:                                # an unclear one belongs to the unclear things
                status[outcome_of(g["status"], r["status"])] += 1
                if g["status"] != r["status"]:
                    confused[f"{g['status']} → {r['status'] or 'unclear'}"] += 1
            evidence["labelled"] += 1
            evidence["covers"] += all(_covered(q, r["evidence"]) for q in g["evidence"])
        text = f"{posts[article]['title']}\n{posts[article]['text']}"
        for r in raw:
            evidence["quotes"] += len(r["evidence"])
            evidence["word_for_word"] += sum(check.is_in(q, text, whole=True) for q in r["evidence"])
            found_by_code += [{"article": article, "finding": f} for f in check.findings(r, posts[article])]

    def share(c: Counter) -> dict:
        """Of what the labels say; what only the answer has is counted beside it."""
        of = c["correct"] + c["missed"] + c["wrong"]
        return {"right": c["correct"], "of": of, "share": rate(c["correct"], of), "invented": c["invented"]}

    content, unsure = rates(total), {k: total[k] for k in ("kept", "guessed", "lost")}
    return {
        "technical": {"posts": len(labels), "usable": len(answers), "share": rate(len(answers), len(labels)), "broken": dict(broken)},
        "content": {**content, "recall_with_broken_posts": rate(content["correct"], content["in_posts"] + unread["missed"])},
        "records": {k: records[k] for k in ("labelled", "found", "repeated", "extra")},
        "fields": {f: rates(c) for f, c in sorted(by_field.items())},
        "names": {f: rates(by_field.get(f, Counter())) for f in ("companies", "commodities", "places")},
        "numbers": {k: share(c) for k, c in parts.items()},
        "status": {**share(status), "confused": dict(confused)},
        "evidence": {"quotes": evidence["quotes"], "word_for_word": rate(evidence["word_for_word"], evidence["quotes"]),
                     "covers_the_label": rate(evidence["covers"], evidence["labelled"])},
        "uncertain": {**unsure, "share": rate(total["kept"], sum(unsure.values())), "needless": needless,
                      "fields": {f: dict(c) for f, c in sorted(unclear.items())}},
        "forced_measures": forced,
        "left_empty_rightly": empty,                       # shown for information; in no rate
        "details": details,
        "code_findings": found_by_code,
    }


def _nothing() -> dict:
    return {**_tidy(schema.blank()), "category": None, "status": None}


def _covered(passage: str, quotes: list[str]) -> bool:
    """At least 60% of the labelled passage's words are in the answer's quotes."""
    wanted, given = Counter(aliases.words(check.plain(passage))), Counter(aliases.words(check.plain(" ".join(quotes))))
    return sum((wanted & given).values()) >= 0.6 * sum(wanted.values())


def compare(posts: dict, labels: dict, first: dict, second: dict) -> dict:
    """Two trials ({"answers": …, "broken": …}) on the posts that both could answer; the technical side of each stays complete."""
    both = set(first["answers"]) & set(second["answers"])
    return {"posts_in_both": len(both),
            **{name: score(posts, labels, t["answers"], t.get("broken"), only=both) for name, t in (("first", first), ("second", second))}}


def text(result: dict) -> str:
    """The report for a person."""
    pct = lambda x: "-" if x is None else f"{x:.1%}"                                            # noqa: E731
    part = lambda n: ("-" if not n["of"] else f"{n['right']}/{n['of']}") + (f" (+{n['invented']} invented)" if n["invented"] else "")      # noqa: E731
    t, c, r, e, u = result["technical"], result["content"], result["records"], result["evidence"], result["uncertain"]
    lines = [f"Technical     usable answers {t['usable']} of {t['posts']} ({pct(t['share'])})",
             *(f"              post {i}: {why}" for i, why in sorted(t["broken"].items())),
             f"Content       precision {pct(c['precision'])} · recall {pct(c['recall'])} · invented {pct(c['invented_share'])}",
             "              " + " · ".join(f"{k} {c[k]}" for k in OUTCOMES if k not in ("kept", "lost")),
             f"              recall if broken posts count as missed: {pct(c['recall_with_broken_posts'])}",
             f"Records       found {r['found']} of {r['labelled']} · repeated {r['repeated']} · extra {r['extra']}",
             "Names         " + " · ".join(f"{k} precision {pct(v['precision'])}, recall {pct(v['recall'])}" for k, v in result["names"].items()),
             "Numbers       " + " · ".join(f"{k} {part(n)}" for k, n in result["numbers"].items()),
             f"Status        {part(result['status'])} right, where the post is clear " + ", ".join(f"[{k}: {n}]" for k, n in result["status"]["confused"].items()),
             f"Evidence      word for word {pct(e['word_for_word'])} · covers the labelled passage {pct(e['covers_the_label'])}",
             f"Unclear       kept unclear {pct(u['share'])} (kept {u['kept']}, guessed {u['guessed']}, lost {u['lost']}) · marked without reason {u['needless']}",
             f"Measure       chosen although the post has none in the list: {result['forced_measures']}",
             f"Left empty    rightly {result['left_empty_rightly']} (in no rate)", "",
             f"{'field':22}{'in posts':>9}{'correct':>9}{'missed':>8}{'wrong':>7}{'invented':>10}{'precision':>11}{'recall':>8}"]
    lines += [f"{f:22}{v['in_posts']:>9}{v['correct']:>9}{v['missed']:>8}{v['wrong']:>7}{v['invented']:>10}{pct(v['precision']):>11}{pct(v['recall']):>8}"
              for f, v in result["fields"].items()]
    return "\n".join(line.rstrip() for line in lines)
