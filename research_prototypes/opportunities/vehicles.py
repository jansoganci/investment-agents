"""What could carry the exposure, how direct it is, and whether Agent 3 can analyse it today.

Agent 3 reads SEC annual reports of US-listed companies and leaves banks, insurers, REITs and utilities out
(`shared.sectors.out_of_scope_for`). Everything else is shown and marked unsupported; nothing is silently dropped."""

from __future__ import annotations

from shared.sectors import out_of_scope_for

SEC_ANNUAL = ("10-K", "20-F", "40-F")

EXPOSURE = {   # type → how the holder is exposed to the commodity
    "us_equity": "equity", "non_us_equity": "equity", "etf_equity": "equity_basket", "etf_physical": "direct",
    "etf_futures": "futures", "future": "futures", "spot": "reference_only",
}


def support(vehicle: dict) -> tuple[bool, str]:
    """(can Agent 3 analyse it today, why)."""
    kind = vehicle["type"]
    if kind == "us_equity":
        if vehicle.get("filer_form") not in SEC_ANNUAL:
            return False, "no_sec_annual_report"
        out = out_of_scope_for(vehicle.get("sic"))
        if out:
            return False, f"out_of_scope:{out}"
        return True, f"sec_filer:{vehicle['filer_form']}"
    if kind == "non_us_equity":
        return False, "not_us_listed"
    return False, "not_a_company"


def describe(vehicle: dict) -> dict:
    supported, reason = support(vehicle)
    return {"id": vehicle["id"], "name": vehicle["name"], "type": vehicle["type"], "company": vehicle.get("company"),
            "agent3": supported, "agent3_reason": reason, "exposure": EXPOSURE[vehicle["type"]]}


def for_development(view, asset: str, companies: list) -> list[dict]:
    """The vehicles of the companies reached, then those that follow the asset itself."""
    mine = [v for v in view.vehicles if v.get("company") in companies]
    asset_wide = [v for v in view.vehicles if not v.get("company") and asset in v.get("assets", ())]
    return [describe(v) for v in sorted(mine, key=lambda v: v["id"]) + sorted(asset_wide, key=lambda v: v["id"])]
