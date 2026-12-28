"""What the news was about: articles per entity, and events per entity apart from them.

Articles come from my confirmed tags and the companies found in a text (the Radar view's mapping). Events come from the stored
analysis, so they exist only for analysed articles. A change of attention is against the days before that had a scan."""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.eye.extract import slugify
from agents.eye.tags import names_close
from shared.radar import aliases, events, report
from shared.radar.digest import source, words
from shared.radar.evidence import supported
from shared.radar.view import entity_of

GROUPS = ("commodity", "company", "sector", "macro", "theme", "region")
BASELINE_DAYS, BASELINE_MIN = 7, 3
RISE_MIN, RISE_FACTOR = 3, 2
FALL_FROM, FALL_FACTOR = 3, 3


@dataclass
class Topic:
    group: str
    label: str
    articles: int
    events: int | None                      # None = none of its articles was analysed
    events_partial: bool                    # some of its articles were not analysed: "at least"
    change: str | None = None               # "new" | "up" | "down"
    usual: float | None = None              # the average of the earlier days


@dataclass
class Topics:
    groups: dict = field(default_factory=dict)          # group → [Topic], most articles first
    compared_days: int = 0                  # earlier days a change was measured against (0 = not measured)


def _region(tag: str) -> str:
    folded = tag.casefold()
    for canonical, (english, turkish) in aliases.TABLES["region"].items():
        if folded == canonical or folded in english or any(folded == name.casefold() for name in turkish):
            return canonical
    return tag


def _tag_idents(article: source.Article, known: dict) -> dict:
    """(group, key) → label, for one article."""
    out = {}
    for name in (*article.tags, *article.companies):
        tag = known.get(name)
        if tag is None or tag["status"] != "confirmed" or (found := entity_of(name, tag)) is None:
            continue
        kind, key, _ = found
        if kind == "commodity":
            out[(kind, slugify(aliases.group(kind, key)[0] or key))] = words.commodity(key)
        elif kind == "sector":
            out[(kind, slugify(key))] = words.SECTORS.get(slugify(key), words.clean(key, 30))
        elif kind == "region":
            out[(kind, slugify(_region(name)))] = words.clean(name, 30)
        else:
            out[(kind, slugify(key))] = words.clean(name, 30)
    return out


def _claim_idents(claim: dict, companies: dict) -> dict:
    """The same identities, from the subjects a claim supports and may count."""
    out = {}
    for subject in claim["subjects"]:
        kind = subject["type"]
        if not supported(subject, claim["reasons"]) or subject.get("counted") is False:
            continue
        name = subject["key"].split(":", 1)[1]
        if kind == "commodity":
            out[(kind, slugify(aliases.group(kind, name)[0] or name))] = words.commodity(name)
        elif kind == "company":
            key = next((key for key, label in companies.items() if names_close(label, subject["name"])), slugify(subject["name"]))
            out[(kind, key)] = companies.get(key) or words.clean(subject["name"], 30)
        elif kind == "sector":
            out[(kind, name)] = words.SECTORS.get(name, words.clean(subject["name"], 30))
        elif kind == "region":
            out[(kind, name)] = words.clean(subject["name"], 30)
        elif kind in ("macro", "theme"):
            table = words.MACRO if kind == "macro" else words.THEMES
            out[(kind, name)] = table.get(name, name)
    return out


def current_claims(conn, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    return report.claims(conn, f"c.article_id IN ({','.join('?' * len(ids))}) AND {events.CURRENT} AND c.verdict != 'rejected'",
                         tuple(ids))


def _covered(conn, window: source.Window) -> bool:
    return any(window.holds(stamp) for stamp, in conn.execute(
        "SELECT created_at FROM eye_scans WHERE outcome IN ('complete', 'partial') AND coalesce(reason, '') != 'baseline'"))


def overview(conn, window: source.Window, articles: list, gathered) -> Topics:
    known = {r[0]: {"kind": r[1], "maps_to": r[2], "us_listed": r[3], "status": r[4]}
             for r in conn.execute("SELECT tag, kind, maps_to, us_listed, status FROM tags")}
    claims = current_claims(conn, [a.id for a in articles])
    member_of = {claim: event for event, ids in events.memberships(conn).items() for claim in ids}

    mentions: dict = {}                     # ident → article ids
    labels: dict = {}
    for article in articles:
        for ident, label in _tag_idents(article, known).items():
            mentions.setdefault(ident, set()).add(article.id)
            labels[ident] = label
    companies = {key: label for (group, key), label in labels.items() if group == "company"}

    happened: dict = {}                     # ident → event ids. A sector or region is rarely a claim's subject, so theirs are
    tagged: dict = {}                       # the events of the articles that carry the tag; an asset's and a company's are its own
    for claim in claims:
        if claim["id"] in member_of:
            tagged.setdefault(claim["article_id"], set()).add(member_of[claim["id"]])
    analysed = {r[0] for r in conn.execute("SELECT DISTINCT article_id FROM radar_enrichments WHERE status = 'ok'")}
    for claim in claims:
        for ident, label in _claim_idents(claim, companies).items():
            labels.setdefault(ident, label)
            mentions.setdefault(ident, set()).add(claim["article_id"])
            if claim["id"] in member_of:
                happened.setdefault(ident, set()).add(member_of[claim["id"]])

    before = []                             # per covered earlier day: ident → number of articles
    for back in range(1, BASELINE_DAYS + 1):
        earlier = window.back(back)
        if not _covered(conn, earlier):
            continue
        count: dict = {}
        for article in source.articles(conn, earlier.start, earlier.end):
            for ident in _tag_idents(article, known):
                count[ident] = count.get(ident, 0) + 1
        before.append(count)

    out = Topics(compared_days=len(before) if len(before) >= BASELINE_MIN else 0)
    for ident, ids in mentions.items():
        group = ident[0]
        found = happened.get(ident, set())
        if group in ("sector", "region"):
            found = found.union(*(tagged.get(i, set()) for i in ids))
        topic = Topic(group, labels[ident], len(ids), len(found) if ids & analysed else None,
                      bool(ids & analysed) and not ids <= analysed)
        if out.compared_days and group not in ("macro", "theme"):       # those come from the analysis, not from tags
            usual = sum(day.get(ident, 0) for day in before) / len(before)
            if topic.articles >= RISE_MIN and topic.articles >= RISE_FACTOR * usual:
                topic.change, topic.usual = ("new" if usual == 0 else "up"), usual
            elif gathered.complete_picture and usual >= FALL_FROM and topic.articles * FALL_FACTOR <= usual:
                topic.change, topic.usual = "down", usual
        out.groups.setdefault(group, []).append(topic)
    for found in out.groups.values():
        found.sort(key=lambda t: (-t.articles, -(t.events or 0), t.label))
    return out
