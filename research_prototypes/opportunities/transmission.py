"""From a development to who gains and who loses, as paths over an explicit graph.

Every edge is one causal link. Two links are allowed even when one is only plausible; a third only when every link on the path
is documented; never more. After a substitute only its producers are followed. A sign travels along the path: it is a
direction to research, not a size. Supply, demand and inventory pressure travel apart and are never netted."""

from __future__ import annotations

from dataclasses import dataclass

from research_prototypes.opportunities.world import RELATIONS, View


@dataclass
class Path:
    family: str              # supply | demand | inventory
    nodes: list              # root … company
    relations: list
    direction: str           # positive | negative | mixed
    documented: bool         # every link has evidence known at the cutoff

    @property
    def links(self) -> int:
        return len(self.relations)


@dataclass
class Target:
    company: str
    role: str                # producer | consumer | supplier | substitute | competitor | affected_producer
    paths: list

    @property
    def directions(self) -> dict[str, str]:
        """family → direction. A company hit by the event itself loses volume while the price helps it: mixed."""
        found: dict = {}
        for path in self.paths:
            found.setdefault(path.family, set()).add(path.direction)
        out = {f: next(iter(seen)) if len(seen) == 1 else "mixed" for f, seen in found.items()}
        return {f: "mixed" for f in out} if self.role == "affected_producer" else out

    @property
    def documented(self) -> bool:
        return any(p.documented for p in self.paths)


def _role(relations: list) -> str:
    last = next((r for r in reversed(relations) if r != "member"), "member")
    if last == "produces" and "drives_demand" in relations:
        return "supplier"                        # a demand beneficiary: its orders matter, not a commodity price
    return {"produces": "producer", "consumes": "consumer", "supplies": "supplier", "substitutes": "substitute",
            "competes": "competitor",
            "drives_demand": "supplier", "member": "producer"}[last]


def walk(view: View, root: str, pressures: dict, rules: dict) -> tuple[list[Path], int]:
    """(every allowed path to a company, how many longer paths were cut)."""
    out_edges: dict = {}
    for edge in view.edges:
        out_edges.setdefault(edge["from"], []).append(edge)
    short, deep = rules["max_links"], rules["max_links_documented"]
    paths, cut = [], 0

    def follow(node, nodes, relations, sign, documented, family, start):
        nonlocal cut
        for edge in out_edges.get(node, ()):
            target = edge["to"]
            if target in nodes:
                continue
            if "substitutes" in relations and edge["relation"] not in ("produces", "member"):
                cut += 1          # a substitute's producers may gain; going on to ITS customers is too thin to follow
                continue
            links = len(relations) + 1
            proven = documented and bool(edge.get("evidence"))
            if links > deep or (links > short and not proven):
                cut += 1
                continue
            new_sign = sign * RELATIONS[edge["relation"]]
            if target in view.companies:
                direction = "mixed" if start == "mixed" else "positive" if new_sign > 0 else "negative"
                paths.append(Path(family, [*nodes, target], [*relations, edge["relation"]], direction, proven))
            else:
                follow(target, [*nodes, target], [*relations, edge["relation"]], new_sign, proven, family, start)

    for family, direction in pressures.items():
        follow(root, [root], [], -1 if direction == "negative" else 1, True, family, direction)
    return paths, cut


def targets(paths: list[Path], affected: list) -> list[Target]:
    by_company: dict = {}
    for path in paths:
        by_company.setdefault(path.nodes[-1], []).append(path)
    out = []
    for company, found in sorted(by_company.items()):
        # the shortest, documented path says what the company is to this development
        best = sorted(found, key=lambda p: (p.links, not p.documented, p.nodes))[0]
        role = "affected_producer" if company in affected else _role(best.relations)
        out.append(Target(company, role, found))
    return out
