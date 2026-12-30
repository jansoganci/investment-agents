"""One question of mine, answered from the stored posts (docs/INTERPRETATION_AGENT.md).

    archive (shared/radar/find.py) ← searches of the model, twice, their words checked against the archive
    → short texts of at most `max_sifted` posts → at most `max_read` posts read whole
    → claims, each with a quote → code checks → a second look at each claim → my news part
    → a separate question that sees only the checked claims: do they answer the question, what may they mean → code checks

Nothing is written: no table, no row in `runs`. The model never decides which of two disagreeing posts is right; both are shown."""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from itertools import zip_longest

from agents.interpretation import prompts
from shared import clock
from shared.bulletin import check
from shared.radar import checks, evidence, find
from shared.radar.executor import Failed

MAX_CALLS = 12               # a stop for a fault in this file; an ordinary question needs 6 to 10
BATCH = 25                   # posts in one sifting question
START_CHARS = 300            # of a post's text, shown for sifting
EXAMPLES = 15                # posts the second round of searches sees
MAX_SEARCHES = 8             # in one round
MAX_CLAIMS, MAX_ITEMS = 12, 4
# how far a post came, in the record: where one was lost tells which step to improve
NOT_SIFTED, UNRELATED, NOT_READ, NO_CLAIM, REMOVED, SHOWN = (
    "over_the_limit", "judged_unrelated", "not_chosen_to_read", "read_without_claim", "claim_removed", "claim_shown")


@dataclass
class Result:
    """Everything about one question: what is shown (render.py) and, with `--record`, what is kept for looking at it later."""

    question: str
    since: str | None = None
    until: str | None = None
    archive: dict = field(default_factory=dict)
    searches: list[dict] = field(default_factory=list)       # {"round", "search", "found"}
    unknown_words: list[str] = field(default_factory=list)   # words the archive does not have in the period
    matched: int = 0
    sifted: dict[int, str] = field(default_factory=dict)     # post id → yes / maybe / no / unanswered
    read: list[dict] = field(default_factory=list)           # {"id", "title", "source", "day", "url", "shortened"}
    trail: dict[int, dict] = field(default_factory=dict)     # every post found → {"stage", "day", "searches"}; no text
    answerable: str = prompts.NO                             # judged on the claims that are left, not on those first proposed
    missing: str | None = None
    claims: list[dict] = field(default_factory=list)
    conflicts: list[list[int]] = field(default_factory=list)
    lost_conflicts: list[dict] = field(default_factory=list)  # {"claims", "posts"}: the other side did not pass the checks
    interpretation: list[dict] = field(default_factory=list)
    dropped_claims: list[dict] = field(default_factory=list)
    dropped_items: list[dict] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)
    model: str = ""

    @property
    def related(self) -> int:
        return sum(verdict != "no" for verdict in self.sifted.values())


def fits(value, schema: dict) -> bool:
    """Does an answer have the form it was asked for? (The few parts of JSON Schema that prompts.py uses.)"""
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if value is None:
        return "null" in kinds
    if "object" in kinds:
        return isinstance(value, dict) and all(k in value and fits(value[k], s) for k, s in schema["properties"].items())
    if "array" in kinds:
        return isinstance(value, list) and all(fits(item, schema["items"]) for item in value)
    if "integer" in kinds:
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, str) and value in schema.get("enum", [value])


class _Model:
    def __init__(self, executor, result: Result):
        self.executor, self.result = executor, result

    def ask(self, name: str, system: str, payload: dict, schema: dict) -> dict:
        if len(self.result.calls) >= MAX_CALLS:
            raise Failed(f"more than {MAX_CALLS} questions to the model for one question of mine")
        answer = self.executor.ask(system, json.dumps(payload, ensure_ascii=False), 16000, schema=schema)
        self.result.calls.append({"name": name, "input": answer.input_tokens, "output": answer.output_tokens})
        self.result.model = answer.recorded
        try:
            value = json.loads(answer.text)
        except ValueError:
            value = None
        if not fits(value, schema):
            raise Failed(f"the answer to '{name}' does not have the form asked for")
        return value


# --- searching -------------------------------------------------------------------------------------------------------

def term(word: str) -> str | None:
    """"kömür*" → '"kömür" *'. Always quoted, so nothing in it can be read as search language. A stem of one or two letters is
    no stem: it is searched as a whole word."""
    words = re.findall(r"\w+", word.replace("_", " "))
    if not words:
        return None
    return f'"{" ".join(words)}"' + (" *" if word.rstrip().endswith("*") and len(words[-1]) > 2 else "")


def build(groups: list[list[str]], known) -> str | None:
    """One search from its groups, without the words the archive does not have. None when a whole group is unknown: without it
    the search would mean something else."""
    parts = []
    for group in groups:
        terms = [t for t in dict.fromkeys(filter(None, map(term, group))) if known(t)]
        if not terms:
            return None
        parts.append("(" + " OR ".join(terms) + ")")
    return " AND ".join(parts) or None


class _Search:
    """The searches of both rounds and what they found, each search with its own list."""

    def __init__(self, archive: find.Archive, result: Result):
        self.archive, self.result = archive, result
        self._counts: dict[str, int] = {}
        self._lists: list[list[dict]] = []

    def _find(self, search: str, limit: int | None = None) -> find.Found:
        return self.archive.find([search], since=self.result.since, until=self.result.until, limit=limit)

    def _known(self, wanted: str) -> bool:
        if wanted not in self._counts:
            self._counts[wanted] = self._find(wanted, 1).total
            if not self._counts[wanted]:
                self.result.unknown_words.append(wanted.replace('"', "").replace(" *", "*"))
        return self._counts[wanted] > 0

    def add(self, searches: list[dict], number: int) -> None:
        made = {s["search"] for s in self.result.searches}
        for groups in [s["groups"] for s in searches][:MAX_SEARCHES]:
            text = build(groups, self._known)
            if text and text not in made:
                made.add(text)
                found = self._find(text)
                self.result.searches.append({"round": number, "search": text, "found": found.total})
                self._lists.append(found.results)
                for post in found.results:
                    kept = self.result.trail.setdefault(post["id"], {"stage": NOT_SIFTED, "day": post["day"], "searches": []})
                    kept["searches"].append(len(self.result.searches))
        self.result.matched = len(self.result.trail)

    def best(self, limit: int) -> list[dict]:
        """The best of each search in turn, so that no broad search pushes the others out."""
        out: dict[int, dict] = {}
        for row in zip_longest(*self._lists):
            for post in filter(None, row):
                out.setdefault(post["id"], post)
        return list(out.values())[:limit]


# --- reading ---------------------------------------------------------------------------------------------------------

def short(post: dict, text: str) -> dict:
    """What sifting sees: title, first lines, and the matching passage when it is not in them."""
    start = " ".join(text.split())[:START_CHARS]
    passage = post["passage"]
    return {"n": post["id"], "day": post["day"], "title": post["title"], "start": start,
            "passage": passage if passage and passage.strip("…") not in start else None}


def shortened(text: str, passage: str | None, limit: int) -> tuple[str, bool]:
    """A post's text, at most `limit` characters: a long one gives its beginning and the part around the matching passage."""
    text = text.strip()
    if len(text) <= limit:
        return text, False
    words = (passage or "").strip("…").split()
    match = re.search(r"\s+".join(map(re.escape, words)), text) if words else None
    if not match or match.end() <= limit:
        return text[:limit], True
    half = limit // 2
    begin = max(half, match.start() - half // 2)
    return f"{text[:half]}\n[…]\n{text[begin:begin + half]}", True


def _said_by(holder: str, source: str) -> bool:
    """Is the holder of a view named in the post? Its first word is enough, whatever ending it has."""
    words = re.findall(r"\w+", find.fold(holder).casefold())
    return bool(words) and re.search(rf"\b{re.escape(words[0])}", find.fold(source).casefold()) is not None


def claim_problem(claim: dict, source: str | None) -> str | None:
    """What code can see: is the quote there word for word, are the numbers in it, is a view given to somebody the post names?"""
    if source is None:
        return "post_unknown"
    quote = checks.plain(claim["quote"])
    if checks.locate(quote, source) < 0:
        return "quote_missing"
    if not checks.QUOTE_MIN <= len(quote) <= checks.QUOTE_MAX:
        return "quote_length"
    if not claim["statement"].strip():
        return "empty"
    if check.missing_in_sources(claim["statement"], [quote]):
        return "number_not_in_quote"
    if claim["kind"] != prompts.FACT and not (claim["holder"] and _said_by(claim["holder"], source)):
        return "holder_not_in_post"
    return None


def item_problem(item: dict, claims: dict[int, dict], conflicts: list[list[int]], companies: set[str]) -> str | None:
    """The border between news and interpretation, as far as code can guard it."""
    based = item["based_on"]
    if not based or any(n not in claims for n in based):
        return "no_basis"
    if not item["text"].strip() or not item["wrong_if"].strip():
        return "incomplete"
    if any(set(group) & set(based) and not set(group) <= set(based) for group in conflicts):
        return "one_side_of_a_conflict"
    said = f"{item['text']} {item['wrong_if']}"
    if check.missing_in_sources(said, [f"{claims[n]['statement']} {claims[n]['quote']}" for n in based]):
        return "number_not_in_basis"
    if check.style_problem(said):
        return "advice"
    if any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", said) for name in companies):
        return "single_company"
    return None


# --- the whole way ---------------------------------------------------------------------------------------------------

def answer(question: str, archive: find.Archive, executor, settings: dict, *, since: str | None = None, until: str | None = None,
           today: str | None = None) -> Result:
    """With `since` or `until` the period the model reads out of the question is not used. Raises what the executor raises."""
    result = Result(question)
    model = _Model(executor, result)
    today = today or clock.today_local()

    plan = model.ask("plan", prompts.PLAN, {"question": question, "today": today}, prompts.PLAN_SCHEMA)
    result.since, result.until = _period(since, until) if since or until else _models_period(plan)
    search = _Search(archive, result)
    search.add(plan["searches"], 1)
    posts, result.archive = archive.posts, archive._extent()
    more = model.ask("more", prompts.MORE, {
        "question": question, "searches": [{"search": s["search"], "found": s["found"]} for s in result.searches],
        "words_not_in_archive": result.unknown_words,
        "posts": [short(p, posts[p["id"]].text) for p in search.best(EXAMPLES)]}, prompts.MORE_SCHEMA)
    search.add(more["searches"], 2)

    found = {p["id"]: p for p in search.best(settings["max_sifted"])}
    if not found:
        return result
    _sift(model, question, found, posts, result)
    chosen = _choose(model, question, found, posts, result, settings["max_read"])
    if not chosen:
        return result

    texts = {}
    for n in chosen:
        texts[n], cut = shortened(posts[n].text, found[n]["passage"], settings["max_chars"])
        result.read.append({"id": n, "title": posts[n].title, "source": posts[n].source, "day": posts[n].day, "url": posts[n].url,
                            "shortened": cut or posts[n].text_status == "cut"})
    _reached(result, chosen, NO_CLAIM)
    said = model.ask("read", prompts.READ, {"question": question, "posts": [
        {"n": n, "day": posts[n].day, "source": posts[n].source, "title": posts[n].title, "text": texts[n]} for n in chosen]},
        prompts.READ_SCHEMA)
    _keep_claims(model, said, {n: posts[n] for n in chosen}, result)
    if result.claims:
        _interpret(model, question, result, {name for p in posts.values() for name in p.companies if len(name) > 2})
    return result


def _reached(result: Result, posts, stage: str) -> None:
    for n in posts:
        if n in result.trail:
            result.trail[n]["stage"] = stage


def _period(since: str | None, until: str | None) -> tuple[str | None, str | None]:
    since, until = find._day(since), find._day(until)
    if since and until and since > until:
        raise find.BadSearch(f"the period ends ({until}) before it begins ({since})")
    return since, until


def _models_period(plan: dict) -> tuple[str | None, str | None]:
    """A day the model got wrong means the whole archive; the answer always shows which period was searched."""
    try:
        return _period(plan["since"], plan["until"])
    except find.BadSearch:
        return None, None


def _sift(model: _Model, question: str, found: dict, posts: dict, result: Result) -> None:
    order = list(found)
    random.Random(0).shuffle(order)            # good posts at the front of a batch make the later ones look worse
    result.sifted = {n: "unanswered" for n in found}
    for at in range(0, len(order), BATCH):
        batch = order[at:at + BATCH]
        said = model.ask("sift", prompts.SIFT, {"question": question, "posts": [short(found[n], posts[n].text) for n in batch]},
                         prompts.SIFT_SCHEMA)
        result.sifted.update({p["n"]: p["related"] for p in said["posts"] if p["n"] in batch})
    _reached(result, (n for n, verdict in result.sifted.items() if verdict == "no"), UNRELATED)
    _reached(result, (n for n, verdict in result.sifted.items() if verdict != "no"), NOT_READ)


def _choose(model: _Model, question: str, found: dict, posts: dict, result: Result, limit: int) -> list[int]:
    """The posts to read whole. One the model gave no verdict on counts as "maybe": it is never lost silently."""
    ready = sorted((n for n in found if result.sifted[n] != "no"), key=lambda n: result.sifted[n] != "yes")
    if len(ready) <= limit:
        return ready
    said = model.ask("pick", prompts.PICK, {"question": question, "limit": limit, "posts": [
        {**short(found[n], posts[n].text), "related": result.sifted[n]} for n in ready]}, prompts.PICK_SCHEMA)
    return list(dict.fromkeys([n for n in said["read"] if n in ready] + ready))[:limit]


def _keep_claims(model: _Model, said: dict, posts: dict, result: Result) -> None:
    """Only a claim that every gate lets through is shown; the others are counted and kept in the record."""
    numbers = _checked(model, said, posts, result)
    _keep_conflicts(said, numbers, posts, result)
    _reached(result, {c["post"] for c in result.dropped_claims if c["post"] in posts}, REMOVED)
    _reached(result, {c["post"] for c in result.claims}, SHOWN)


def _checked(model: _Model, said: dict, posts: dict, result: Result) -> dict[int, int]:
    """The model's number of each claim that passed → its number in the answer."""
    ready: dict[int, dict] = {}
    for claim in said["claims"]:
        post = posts.get(claim["post"])
        source = f"{post.title}\n{post.text}" if post else None
        problem = ("too_many" if len(ready) >= MAX_CLAIMS else "same_id" if claim["id"] in ready else claim_problem(claim, source))
        if problem:
            result.dropped_claims.append({**claim, "problem": problem})
            continue
        quote = checks.plain(claim["quote"])
        ready[claim["id"]] = {**claim, "quote": quote, "day": post.day, "source": post.source, "url": post.url, "title": post.title,
                              "around": evidence.around(source, checks.locate(quote, source), len(quote))}
    if not ready:
        return {}
    verdicts = model.ask("check", prompts.CHECK, {"claims": [
        {"id": n, "title": c["title"], "quote": c["quote"], "around": " ".join(reversed(c["around"][1:])) + " " + "".join(c["around"][:1]),
         "kind": c["kind"], "holder": c["holder"], "statement": c["statement"]} for n, c in ready.items()]}, prompts.CHECK_SCHEMA)
    by_id = {v["id"]: v for v in verdicts["claims"]}
    numbers: dict[int, int] = {}
    for n, claim in ready.items():
        claim.pop("around")
        verdict = by_id.get(n)
        if verdict and verdict["supported"] == prompts.YES:
            numbers[n] = len(result.claims) + 1
            result.claims.append({**claim, "id": numbers[n]})
        else:
            result.dropped_claims.append({**claim, "problem": "not_supported", "reason": verdict["reason"] if verdict else "no verdict"})
    return numbers


def _keep_conflicts(said: dict, numbers: dict[int, int], posts: dict, result: Result) -> None:
    """Which claims disagree, numbered as shown. A side that did not pass the checks is not repeated as news, but that it was there is
    told, with its post, so that a disagreement never vanishes silently."""
    first = {c["id"]: c for c in reversed(said["claims"])}
    for group in said["conflicts"]:
        kept = sorted({numbers[n] for n in group["claims"] if n in numbers})
        if len(kept) > 1 and kept not in result.conflicts:
            result.conflicts.append(kept)
        lost = sorted({first[n]["post"] for n in group["claims"] if n in first and n not in numbers and first[n]["post"] in posts})
        if kept and lost:
            result.lost_conflicts.append({"claims": kept, "posts": [
                {"id": n, "title": posts[n].title, "source": posts[n].source, "day": posts[n].day, "url": posts[n].url} for n in lost]})


def _interpret(model: _Model, question: str, result: Result, companies: set[str]) -> None:
    """Is the question answered by what is left, and what may it mean? A question of its own that sees the checked claims and never a
    post, so nothing unchecked can come in here."""
    said = model.ask("interpret", prompts.INTERPRET, {
        "question": question, "conflicts": result.conflicts,
        "disputed": sorted({n for lost in result.lost_conflicts for n in lost["claims"]}),
        "claims": [{k: c[k] for k in ("id", "day", "kind", "holder", "statement")} for c in result.claims]}, prompts.INTERPRET_SCHEMA)
    result.answerable, result.missing = said["answerable"], said["missing"]
    claims = {c["id"]: c for c in result.claims}
    for item in said["items"] if result.answerable != prompts.NO else []:
        item = {**item, "based_on": sorted(set(item["based_on"]))}
        problem = "too_many" if len(result.interpretation) >= MAX_ITEMS else item_problem(item, claims, result.conflicts, companies)
        if problem:
            result.dropped_items.append({**item, "problem": problem})
        else:
            result.interpretation.append(item)
