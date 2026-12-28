"""The one place that knows the engine's impact rules (`shared/radar/impacts.py`). It asks them for the rows of a group of
claims and puts each row in a column. No rule of its own about which way anything goes.

Two shapes of the rules are read: rows that say which driver they come from (`via`, rules version 3), and rows that do not
(version 2). For version 2 the rules are asked once per driver family, so that supply, demand and inventory are never merged
into one direction."""

from __future__ import annotations

from shared.radar.export_v2 import contract

DRIVERS = ("supply", "demand", "inventory")


class Rules:
    def __init__(self, impacts=None, version: int | None = None):
        """`impacts(claims) -> rows`. Without it, the rules of this checkout."""
        if impacts is None:
            from shared.radar import impacts as engine
            impacts, version = engine.impacts, engine.RULES_VERSION
        self.impacts = impacts
        self.version = version or 0

    def rows(self, claims: list[dict]) -> list[dict]:
        rows = self.impacts(claims)
        if all("via" in row for row in rows):
            return rows
        out = [{**row, "via": None} for row in rows if row["basis"] not in ("rule", "hypothesis")]
        for family in DRIVERS:
            part = [c for c in claims if (c.get("effect") or "").startswith(family + "_")]
            out += [{**row, "via": family} for row in self.impacts(part) if row["basis"] in ("rule", "hypothesis")]
        return out


def family(row: dict) -> str | None:
    """The column of a row, or None for a row that is not exported (the entity is not settled or not supported)."""
    status = "hypothesis" if row["basis"] == "hypothesis" else row["status"]
    if status in ("forecast", "hypothesis"):
        return status
    if status in contract.UNCONFIRMED_STATUSES:
        return "unconfirmed"
    if status != "confirmed":
        return None
    if row["metric"] == "price" and row["entity"].startswith("commodity:"):
        return f"{row['via']}_pressure" if row["basis"] == "rule" else "observed"
    return "reported"


def signal(row: dict) -> dict | None:
    """An impact row as a `radar.v2` signal."""
    name = family(row)
    if name is None:
        return None
    status = "hypothesis" if row["basis"] == "hypothesis" else row["status"]
    via = row.get("via")          # version 3 names a hypothesis after its column ("supply_pressure"), a rule after its driver
    return {"family": name, "entity": row["entity"], "metric": row["metric"], "direction": row["direction"], "status": status,
            "counted": name in contract.COUNTED_FAMILIES, "basis": row["basis"], "via": via.removesuffix("_pressure") if via else None,
            "confidence": row["confidence"], "claims": sorted(row["claim_ids"])}
