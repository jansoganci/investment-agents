"""Who or what a claim is about, as a stable key worked out in code from my confirmed tags and SEC's company list. A model's
ticker is never used (none is asked), and a bare symbol is never an identity ("AAL" is Anglo American in the Radar data and
American Airlines in the US).

    commodity:copper · company:sec:<CIK> · company:<EXCHANGE>:<SYMBOL> · company:us:<TICKER> (SEC not reachable)
    company:name:<slug> · region:<slug> · sector:<slug> · theme:<name> · macro:<name> · chain:<name>"""

from __future__ import annotations

from agents.eye.companies import named_in
from agents.eye.extract import slugify
from agents.eye.tags import SecList, names_close, tokens
from shared import config, sec
from shared.radar import aliases, checks, evidence, mention
from shared.radar.extract import CHAINS, MACRO, THEMES

LISTS = {"theme": THEMES, "macro": MACRO, "chain": CHAINS}


def _other_kind(kind: str, refers: str) -> bool:
    """Is the word that points back a listed commodity or region, where the subject is something else? Only a single word is
    judged: "the stocks in China" points to stocks, not to China."""
    found = aliases.words(refers) if len(refers.split()) == 1 else []
    return any(aliases.mentions(other, name, found) for other in ("commodity", "region") if other != kind
               for name in aliases.TABLES[other])


class Resolver:
    """One per run: the confirmed tags are read once and SEC's list is loaded at most once."""

    def __init__(self, conn, seclist: SecList | None = None):
        self.tags = {name: {"kind": kind, "maps_to": maps_to, "exchange": exchange, "us_listed": us, "source": source}
                     for name, kind, maps_to, exchange, us, source in conn.execute(
                         "SELECT tag, kind, maps_to, exchange, us_listed, source FROM tags WHERE status = 'confirmed'")}
        self.seclist = seclist or SecList()

    def _canonical(self, kind: str, name: str) -> tuple[str, set[str]]:
        """(the name the key is made of, the confirmed tags that stand for it). Synonyms ("oil", "crude oil") give one key:
        the one my tags already use, else the table's."""
        tag = self.tags.get(name)
        if tag and tag["kind"] == kind == "commodity" and tag["maps_to"]:
            name = tag["maps_to"]
        canonical, same = aliases.group(kind, name)
        mine = {t: row["maps_to"] or t for t, row in self.tags.items()
                if row["kind"] == kind and (row["maps_to"] or t).lower() in same}
        if kind == "commodity":
            used = sorted({value.lower() for value in mine.values()})
            chosen = canonical if not used or canonical in used else used[0]
            return (chosen or name).strip().lower(), set(mine)
        return canonical or name, set(mine)

    def _company_tag(self, name: str):
        companies = [(n, t) for n, t in self.tags.items() if t["kind"] == "company"]
        for n, tag in companies:
            if slugify(n) == slugify(name):
                return n, tag
        for n, tag in companies:
            if names_close(n, name):
                return n, tag
        return None, None

    def _company(self, name: str) -> tuple[str, str]:
        _, tag = self._company_tag(name)
        return self._company_key(name, tag)

    def _company_key(self, name: str, tag: dict | None) -> tuple[str, str]:
        fallback = (f"company:name:{slugify(name)}", "none")
        if tag is None:
            return fallback
        symbol = (tag["maps_to"] or "").strip().upper()
        by_me = "user" if tag["source"] == "user" else "none"
        if tag["us_listed"] == 1 and symbol:
            try:
                found = self.seclist.find(symbol)
            except (sec.SecError, config.SettingMissing):
                return f"company:us:{symbol}", "none"
            return (f"company:sec:{found['cik']}", "sec") if found else (f"company:us:{symbol}", by_me)
        if tag["us_listed"] == 0 and symbol and tag["exchange"]:
            return f"company:{slugify(tag['exchange']).upper()}:{symbol}", by_me
        return fallback

    # --- extract.v3 ------------------------------------------------------------------------------------------------------

    def _same_company(self, name: str) -> dict | None:
        """My confirmed tag for exactly this name (legal words aside). A close name is not the same company: "Glencore Nickel"
        is not "Glencore", so nothing is merged on closeness."""
        wanted = tokens(name)
        for other, tag in self.tags.items():
            if tag["kind"] == "company" and (slugify(other) == slugify(name) or (wanted and tokens(other) == wanted)):
                return tag
        return None

    def _similar_companies(self, name: str) -> list[str]:
        return sorted(n for n, t in self.tags.items() if t["kind"] == "company" and names_close(n, name))

    def _includes_site(self, name: str, anchor: str, companies) -> bool:
        """Is the name a company and the claim's mine or plant put together ("Kurgu Uydurma" for Kurgu's Uydurma mine)?"""
        site, words = tokens(anchor), tokens(name)
        if not site or not site < words:
            return False
        rest = words - site
        known = [n for n, t in self.tags.items() if t["kind"] == "company"] + [n for n in companies if n != name]
        return any(tokens(n) == rest for n in known)

    def _company_v3(self, out: dict, subject: dict, evidence_at: str | None, texts: tuple, site: str = "",
                    companies=()) -> str | None:
        name = out["name"]
        tag = self._same_company(name)
        out["key"], out["verified_by"] = self._company_key(name, tag)
        said = mention.without_endings(subject.get("mention") or "")
        written = evidence_at and (mention.longer_name(said, texts) or said)
        if (written and site and tokens(written) > tokens(name) and tokens(written) - tokens(name) <= tokens(site)
                and not tokens(name) <= tokens(site)):       # a "site" that carries the company's name is no site
            written = said                                   # the next words name the claim's mine or plant, not a company
        if site and self._includes_site(name, site, companies):
            out.update(key=f"company:name:{slugify(name)}", verified_by="none", counted=False, pending="facility_in_name")
            return "company_includes_facility"
        if written and tokens(written) > tokens(name):
            # the post writes more than the model did ("Glencore Nickel"): it never gets the shorter company's key by itself
            out.update(key=f"company:name:{slugify(written)}", verified_by="none", counted=False, pending="longer_name",
                       written=written, similar=[name])
            return "company_longer_name"
        if evidence_at and tokens(said) != tokens(name):
            theirs = self._same_company(said)
            if not (tag and theirs and tag["maps_to"] and tag["maps_to"] == theirs["maps_to"]):
                out.update(counted=False, pending="mention_unverified")
                return "mention_unverified"
        if tag is None and (similar := self._similar_companies(name)):
            out.update(key=f"company:name:{slugify(name)}", verified_by="none", counted=False, pending="similar_company",
                       similar=similar)
            return "company_ambiguous"
        return None

    def _similar_assets(self, kind: str, name: str) -> list[str]:
        """Listed names that share a whole word with an unknown one ("copper concentrate" and copper)."""
        words = set(name.lower().split())
        return sorted(canonical for canonical, (english, _) in aliases.TABLES[kind].items()
                      if any(words & set(n.split()) for n in {canonical, *english}))

    def _tagged(self, kind: str, name: str) -> str | None:
        """The listed name a confirmed tag of this kind gives a word, or None."""
        row = self.tags.get(name)
        if not row or row["kind"] != kind:
            return None
        value = row["maps_to"] or name
        return aliases.group(kind, value)[0] or value.lower()

    def _asset_v3(self, out: dict, subject: dict, quote: str, evidence_at: str | None, vetoes: bool) -> str | None:
        kind, name = subject["type"], out["name"]
        table = aliases.group(kind, name)[0]
        mine = any(row["kind"] == kind and (row["maps_to"] or tag).lower() == name.lower() for tag, row in self.tags.items())
        canonical, _ = self._canonical(kind, name)
        if table is None and not mine and self._tagged(kind, name) is None:      # unknown: kept, never forced into a list
            out.update(key=f"{kind}:unlisted:{slugify(name)}", listed=False, counted=False, pending="unlisted")
            if similar := self._similar_assets(kind, name):                      # could be one of these: not for code to say
                out.update(pending="similar_asset", similar=similar)
            return "entity_unlisted"
        out["key"] = f"commodity:{canonical}" if kind == "commodity" else f"{kind}:{slugify(canonical)}"
        out["listed"] = True
        if not evidence_at or not vetoes:
            return None
        known_as = aliases.group(kind, canonical)[0] or canonical.lower()
        said = mention.usable(subject.get("mention"))
        reason = mention.veto(kind, known_as, said, quote, self._tagged(kind, mention.without_endings(said)))
        if reason:
            out["evidence"] = None
        return reason

    def _rival(self, subject: dict, companies, reporters):
        """A function text → does it name another candidate of this subject's kind? Only names code knows: the tables, my
        tags and, for companies, those of this post and answer, without who only reports (`reporters`, as name tokens)."""
        kind, name = subject["type"], subject["name"]
        if kind == "company":
            find = self._companies(list(companies), name)
            return lambda text: any(tokens(other) not in reporters for other in find(text) - {name})
        canonical, mine = self._canonical(kind, name)
        known_as = aliases.group(kind, canonical)[0] or canonical.lower()
        find = self._finder(kind, known_as, mine)
        allowed = {known_as} | evidence.RELATED.get(known_as, set())
        return lambda text: bool(find(text) - allowed)

    def resolve_v3(self, subject: dict, claim: dict, title: str | None, text: str, article_kind: str,
                   vetoes: bool = True, companies=(), reporters=()) -> tuple[dict, str | None]:
        """(the subject with its key and where it is supported; the reason the claim is flagged, or None). Nothing is
        dropped: what cannot be counted is kept for review."""
        kind = subject["type"]
        out = {**subject, "slug": slugify(subject["name"]), "verified_by": "none", "counted": True}
        if kind in LISTS:
            wanted = slugify(subject["name"]).replace("-", "_")
            out["key"], out["counted"] = f"{kind}:{wanted}", wanted in LISTS[kind]
            return out, None
        quote = claim.get("quote") or ""
        later = (claim.get("version") or 3) >= 4
        at, why = mention.place(subject, quote, title, text, article_kind, self._rival(subject, companies, reporters) if later else None)
        if later and at:
            refers = mention.referring(subject, quote)
            if at != "quote" and _other_kind(kind, refers):
                at, why = None, "reference_type"            # "the country" cannot be a metal
            else:
                out["reference"] = "explicit" if at == "quote" else "coreference" if refers else "implicit"
        out["evidence"] = at
        if why == "mention_title_only":
            out["seen"] = "title"
        if kind == "company":
            site = claim.get("anchor") or "" if later else ""
            problem = self._company_v3(out, subject, at, (title, text), site, companies)
        else:
            problem = self._asset_v3(out, subject, quote, at, vetoes)
        if out.get("affects") == "unclear":                 # the model abstained: kept, counted nowhere, asked of nobody
            out["evidence"], why, problem = None, None, None
        if claim.get("quote_start", 0) < 0:          # no passage to be local to: the claim is rejected for that already
            return out, None
        return out, why or problem

    # --- extract.v2 (stored answers) ---------------------------------------------------------------------------------------

    def _finder(self, kind: str, name: str, mine: set[str]):
        """A function text → the canonical names of this kind that it mentions: the table's, my tags' and this one."""
        known: dict[str, set[str]] = {canonical: set() for canonical in aliases.TABLES[kind]}
        for tag, row in self.tags.items():
            if row["kind"] == kind:
                value = row["maps_to"] or tag
                known.setdefault(aliases.group(kind, value)[0] or value.lower(), set()).add(tag)
        known.setdefault(name, set()).update(mine)

        def find(text: str) -> set[str]:
            found = aliases.words(text)
            return {canonical for canonical, tags in known.items() if aliases.mentions(kind, canonical, found, tags)}
        return find

    def _companies(self, others: list[str], name: str):
        """A function text → which of the known companies it mentions (`name` stands for itself and its close spellings)."""
        known = {n for n, tag in self.tags.items() if tag["kind"] == "company"} | set(others) | {name}

        def find(text: str) -> set[str]:
            return {name if names_close(n, name) else n for n in known if named_in(n, None, text)}
        return find

    @staticmethod
    def _elsewhere(claim: dict) -> str | None:
        """A passage that is not in the post is rejected for that alone: there is no place to be near."""
        return "entity_not_local" if claim.get("quote_start", -1) >= 0 else None

    def resolve(self, subject: dict, title: str | None, text: str, article_tags: list[str], claim: dict | None = None,
                companies: list[str] = ()) -> tuple[dict | None, str | None]:
        """(the subject with `key`, `slug`, `verified_by`, `counted`, `evidence`, or None when it is dropped; the reason the
        claim is flagged, or None). `claim` = its checked passage (without one, the whole text counts as the passage);
        `companies` = the other company names of the same answer."""
        kind, name = subject["type"], subject["name"]
        out = {**subject, "slug": slugify(name), "verified_by": "none", "counted": True}
        claim = claim or {"quote": checks.plain(text), "quote_start": 0}
        quote = claim.get("quote") or ""
        where = dict(levels=evidence.around(text, claim.get("quote_start", -1), len(quote)), title=title or "",
                     tags=". ".join(article_tags), text=text)
        if kind == "company":
            if not named_in(name, title, text):
                return None, "company_not_named"               # a company the post does not name: dropped
            out["key"], out["verified_by"] = self._company(name)
            out["evidence"] = evidence.support(name, claim, self._companies(companies, name), **where)
            return out, None if out["evidence"] else self._elsewhere(claim)
        if kind in LISTS:
            wanted = slugify(name).replace("-", "_")
            out["key"], out["counted"] = f"{kind}:{wanted}", wanted in LISTS[kind]     # outside the list: kept, not counted
            return out, None
        canonical, mine = self._canonical(kind, name)
        out["key"] = f"commodity:{canonical}" if kind == "commodity" else f"{kind}:{slugify(canonical)}"
        known_as = aliases.group(kind, canonical)[0] or canonical.lower()
        out["evidence"] = evidence.support(known_as, claim, self._finder(kind, known_as, mine), **where)
        if out["evidence"]:
            return out, None
        anywhere = self._finder(kind, known_as, mine)(f"{title or ''}. {text}. {'. '.join(article_tags)}")
        if known_as not in anywhere:
            return out, "entity_not_named"
        return out, self._elsewhere(claim)
