"""One week, start to end, from a View only:

    evidence → six questions → transmission → exposure → vehicles → challenge → research now / watch / archive → snapshot

Pure: the same world, date, rules and previous snapshot give the same result. Nothing is stored; the caller keeps the
snapshot, and the next week and the historical evaluation read it."""

from __future__ import annotations

import hashlib
import json

from research_prototypes.opportunities import challenge, exposure, selection, significance, transmission, vehicles
from research_prototypes.opportunities.world import View, World, rules as load_rules


def assess(view: View, development: dict, rules: dict) -> dict:
    evidence = view.evidence_of(development["id"])
    asset = development["asset"]
    symbol = view.nodes[asset].get("symbol")
    pressures = significance.pressures(evidence)
    paths, cut = transmission.walk(view, asset, pressures, rules)
    targets = transmission.targets(paths, development.get("affected", []))
    companies = [t.company for t in targets]
    found_vehicles = vehicles.for_development(view, asset, companies)

    # a guessed link's share price says nothing about this event, and the hit company's own fall is not the opportunity
    proven = {t.company for t in targets if t.documented and t.role != "affected_producer"}
    watched = [(symbol, view.basket)] + [(v["id"], view.market) for v in found_vehicles if v["company"] in proven]
    material, share = significance.material(evidence, rules)
    answers = {"changed": significance.changed(evidence), "material": material,
               "duration": significance.duration(evidence, rules), "expectation": significance.expectation(evidence),
               "priced_in": significance.priced_in(view, evidence, watched, rules),
               "testable": significance.testable(development)}

    exposures = []
    for target in targets:
        directions = set(target.directions.values())
        direction = next(iter(directions)) if len(directions) == 1 else "mixed"
        exposures.append(exposure.assess(view, target.company, target.role, asset, direction, rules))

    gaps = [{"question": name, "why": a.code} for name, a in answers.items() if a.value == "unknown"]
    gaps += [{"company": e.company, "metrics": [metric for _, metric in e.missing]} for e in exposures if e.missing]
    proven_companies = {t.company for t in targets if t.documented}
    testable = material.value != "unknown" and any(
        e.company in proven_companies and exposure.CORE[e.role] in e.known for e in exposures)
    return {"id": development["id"], "development": development, "evidence": evidence, "pressures": pressures,
            "answers": answers, "share": share, "paths": paths, "cut": cut, "targets": targets, "exposures": exposures,
            "vehicles": found_vehicles,
            "challenge": challenge.review(view, development, evidence, list(pressures), symbol, gaps, testable, rules)}


def _entry(view: View, a: dict, previous: dict | None) -> dict:
    by_company = {t.company: t for t in a["targets"]}
    candidates = []
    for v in a["vehicles"]:
        target = by_company.get(v["company"])
        listed = next(x for x in view.vehicles if x["id"] == v["id"])
        candidates.append({"vehicle": v["id"], "company": v["company"], "agent3": v["agent3"],
                           "role": target.role if target else "asset",
                           "directions": target.directions if target else dict(a["pressures"]),
                           "benchmark": listed.get("benchmark") or view.market})
    ids = [e["id"] for e in a["evidence"]]
    researched = ({"as_of": view.as_of, "evidence_ids": ids} if a["bucket"] == selection.RESEARCH
                  else (previous or {}).get("researched"))          # remembered through the weeks in between
    return {"development": a["id"], "bucket": a["bucket"], "reasons": a["reasons"], "novelty": a["novelty"],
            "researched": researched,
            "asset_symbol": view.nodes[a["development"]["asset"]].get("symbol"), "basket": view.basket,
            "evidence_ids": ids, "candidates": candidates,
            "invalidation": [{k: c[k] for k in ("metric", "op", "threshold", "by")} for c in a["challenge"]["invalidation"]],
            "review_on": a["challenge"]["review_on"]}


def digest(snapshot: dict) -> str:
    body = {k: v for k, v in snapshot.items() if k != "digest"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def week(world: World, as_of: str, previous: dict | None = None, rules: dict | None = None) -> dict:
    rules = rules or load_rules()
    view = View(world, as_of)
    if previous:
        if digest(previous) != previous["digest"]:
            raise ValueError("the previous snapshot was changed after it was written")
        if previous["as_of"] >= as_of:
            raise ValueError("the previous snapshot is not older than this week")
    before = {e["development"]: e for e in (previous or {}).get("entries", [])}
    assessments = []
    for development in view.developments:
        a = assess(view, development, rules)
        old = before.get(a["id"])
        a["novelty"] = selection.novelty(a["evidence"], old)
        if old and a["novelty"] == "repeat" and old["review_on"] > as_of:
            a["challenge"]["review_on"] = old["review_on"]
        assessments.append(a)
    buckets = selection.select(assessments, before, as_of, rules)
    due = sorted(e["development"] for e in before.values() if e["bucket"] != selection.ARCHIVE and e["review_on"] <= as_of)
    snapshot = {"as_of": as_of, "rules_version": rules["version"],
                "entries": [_entry(view, a, before.get(a["id"])) for name in buckets for a in buckets[name]]}
    snapshot["digest"] = digest(snapshot)
    return {"as_of": as_of, "view": view, "buckets": buckets, "review_due": due, "snapshot": snapshot, "rules": rules}
