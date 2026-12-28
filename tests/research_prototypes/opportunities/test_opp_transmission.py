from research_prototypes.opportunities import transmission
from research_prototypes.opportunities.world import View


def graph(data, edges, companies=("co:x",)):
    data.nodes.update({n: {"label": n} for n in ("root", "a", "b", "c")})
    data.companies.update({c: {"name": c} for c in companies})
    data.edges = [{"from": f, "to": t, "relation": r, "evidence": "doc" if doc else None, "known_from": "2030-01-01"}
                  for f, t, r, doc in edges]
    return View(data, "2030-03-10")


def reached(data, rules, edges, pressures=None, **kw):
    return transmission.walk(graph(data, edges, **kw), "root", pressures or {"supply": "positive"}, rules)


def test_two_links_may_be_a_guess_a_third_must_be_documented(data, rules):
    two = [("root", "a", "consumes", False), ("a", "co:x", "member", False)]
    assert len(reached(data, rules, two)[0]) == 1
    three = [("root", "a", "consumes", True), ("a", "b", "supplies", True), ("b", "co:x", "member", True)]
    assert reached(data, rules, three)[0][0].documented
    weak = [three[0], ("a", "b", "supplies", False), three[2]]
    paths, cut = reached(data, rules, weak)
    assert (paths, cut) == ([], 1)


def test_never_a_fourth_link(data, rules):
    four = [("root", "a", "consumes", True), ("a", "b", "supplies", True), ("b", "c", "supplies", True),
            ("c", "co:x", "member", True)]
    assert reached(data, rules, four)[0] == []


def test_after_a_substitute_only_its_producers_are_followed(data, rules):
    edges = [("root", "a", "substitutes", True), ("a", "co:x", "produces", True), ("a", "co:y", "consumes", True)]
    paths, cut = reached(data, rules, edges, companies=("co:x", "co:y"))
    assert [p.nodes[-1] for p in paths] == ["co:x"] and cut == 1


def test_signs_follow_the_path(data, rules):
    edges = [("root", "co:x", "produces", True), ("root", "co:y", "consumes", True)]
    up, _ = reached(data, rules, edges, companies=("co:x", "co:y"))
    down, _ = reached(data, rules, edges, {"supply": "negative"}, companies=("co:x", "co:y"))
    assert {p.nodes[-1]: p.direction for p in up} == {"co:x": "positive", "co:y": "negative"}
    assert {p.nodes[-1]: p.direction for p in down} == {"co:x": "negative", "co:y": "positive"}


def test_a_competitor_of_a_surge_is_hurt_and_named_as_one(data, rules):
    paths, _ = reached(data, rules, [("root", "co:x", "competes", True)], {"supply": "negative"})
    target = transmission.targets(paths, [])[0]
    assert (target.role, target.directions) == ("competitor", {"supply": "negative"})


def test_a_producer_hit_by_the_event_is_mixed(data, rules):
    paths, _ = reached(data, rules, [("root", "co:x", "produces", True)])
    target = transmission.targets(paths, ["co:x"])[0]
    assert (target.role, target.directions) == ("affected_producer", {"supply": "mixed"})


def test_a_cycle_ends(data, rules):
    edges = [("root", "a", "supplies", True), ("a", "root", "supplies", True), ("a", "co:x", "member", True)]
    assert len(reached(data, rules, edges)[0]) == 1
