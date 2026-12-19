"""Read figures out of SEC companyfacts, with a trace for every figure (roadmap section 3, "SEC data — synonym method").

    f = Facts(company_facts_json, submissions_json)
    f.ends                     the year ends looked at: up to 6 annual year ends + the last 4 quarters (TTM) if newer
    f.annual("revenue")        {end: Value} — each year tries the synonym list in order (a renamed tag is caught)
    f.instant("cash", end)     a balance-sheet figure at a year end (TTM point: the latest quarter)
    f.liquid()                 cash + short-term investments + current marketable securities (parts added)
    f.debt()                   reconciled borrowings including finance leases, with the contributing balance-sheet facts
    f.misses                   figures not found: year, figure, names tried (→ `missing_data`)

Missing is not zero: a figure that is not found is simply absent (None), never 0.

The last 4 quarters (TTM, US filers with a 10-Q newer than the last annual report): a flow figure = the last annual figure +
this year-to-date − last year's same period (= the 4 latest quarters summed; Q4 is the year minus 9 months). SEC reports cash
flow cumulatively. EPS instead needs the diluted average across the same days. Balance-sheet figures come from the latest quarter. 20-F filers are
annual only.
"""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass, field, replace
from datetime import date
from math import isclose, isfinite, prod

from shared.sec import FORMS_ANNUAL, FORMS_QUARTER
from shared.sec import events as events_mod
from shared.sec.synonyms import (DEBT_CURRENT_TOTAL, DEBT_GROUPS, DEBT_LAST_RESORT, DEBT_PAIRS, INSTANT, SHORT_TERM_DEBT, SYNONYMS,
                                 UNIT_KIND, FINANCE_LEASES, INCLUSIVE_DEBT, INCLUSIVE_LT, INCLUSIVE_TOTAL, debt_balance_names)

SPLIT_RATIOS = (2, 3, 4, 5, 8, 10, 20)
# Only corroborate familiar ratios. Provider events also include spin-offs.
FRACTIONAL_SPLITS = (3 / 2, 4 / 3, 5 / 4, 6 / 5)
SPLIT_FACTORS = SPLIT_RATIOS + FRACTIONAL_SPLITS
SPLIT_FACTORS += tuple(1 / x for x in SPLIT_FACTORS)
COMMON_BASIC = "NetIncomeLossAvailableToCommonStockholdersBasic"
COMMON_DILUTED = "NetIncomeLossAvailableToCommonStockholdersDiluted"
EVIDENCE_SHARES = ("NumberOfSharesOutstanding", "CommonStockSharesOutstanding")  # also read when judging a split event
SAME_DAY = 10  # fiscal-year ends less than 10 days apart are the same year (52/53-week years)


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _days(a: str, b: str) -> int:
    return (_d(b) - _d(a)).days


def matched_year(end: str, years: int, candidates: list[str]) -> str | None:
    """Same fiscal period, allowing the usual drift for a 52/53-week calendar."""
    d = _d(end)
    try:
        target = d.replace(year=d.year - years)
    except ValueError:  # February 29
        target = d.replace(year=d.year - years, day=28)
    matches = [e for e in candidates if abs((_d(e) - target).days) < SAME_DAY]
    return matches[0] if len(matches) == 1 else None


@dataclass
class Value:
    value: float
    tag: str
    form: str
    accn: str | None
    end: str
    filed: str = ""
    parts: dict = field(default_factory=dict)  # for sums: tag → value
    ttm: dict = field(default_factory=dict)  # for the last 4 quarters: annual, ytd, ytd_previous_year
    start: str | None = None

    @property
    def tags(self) -> list[str]:
        return list(self.parts) if self.parts else [self.tag]


def share_factor(a: Value, b: Value, splits) -> float | None:
    """Multiplier from a's share basis to b's. A restatement can postdate the period by years."""
    if not all(isfinite(x.value) and x.value > 0 for x in (a, b)):
        return None
    if a.filed > b.filed:
        factor = share_factor(b, a, splits)
        return 1 / factor if factor else None
    change = b.value / a.value
    if not isfinite(change) or change <= 0:
        return None
    events = []
    for day, raw in splits or ():
        if not a.filed < day <= b.filed:
            continue
        if not isfinite(raw) or raw <= 0:
            return None
        if abs(raw - 1) < .06:  # e.g. a 1.054 distribution
            continue
        k = next((x for x in SPLIT_FACTORS if isclose(raw, x, rel_tol=1e-6)), None)
        if k is None:
            return None
        events.append(k)
    if events:
        factor = prod(events)
        if abs(change / factor - 1) < .06:
            return factor
        # Similar counts may already include the action. Never apply it twice.
        if abs(change - 1) >= .06:
            return None
    # Do not silently combine an apparent fractional split when confirmation is absent.
    if any(isclose(max(change, 1 / change), k, rel_tol=1e-6) for k in FRACTIONAL_SPLITS):
        return None
    # A possible 2:1 (or reverse) jump or larger needs confirmation.
    if change <= .5 * 1.06 or change >= 2 * .94:
        return None
    return 1


def _eps_matches(profit, count, reported):
    """Allow rounding of the reported EPS and of inputs published in whole millions."""
    if reported is None or profit is None or not all(map(isfinite, (profit, count, reported))) or count <= 0:
        return False
    gap = abs(profit / count - reported)
    if gap <= .005000001:
        return True
    # CompanyFacts lacks the original decimals attribute. Limit extra latitude
    # to half a cent and require overlap with the rounded EPS interval.
    if gap > .010000001 or abs(profit) < 1e6 or count < 1e6:
        return False
    dp = 500_000 if profit % 1e6 == 0 else 0
    ds = 500_000 if count % 1e6 == 0 else 0
    low = max(0, abs(profit) - dp) / (count + ds)
    high = (abs(profit) + dp) / (count - ds)
    return profit * reported >= 0 and low <= abs(reported) + .005 and high >= abs(reported) - .005


class Facts:
    def __init__(self, companyfacts: dict, submissions: dict | None = None, quarters: bool = True,
                 user_values: dict | None = None):
        """`user_values`: {(figure, year): value} I entered with /data — used only where SEC has nothing (source: user)."""
        self.user_values = user_values or {}
        all_facts = companyfacts.get("facts", {})
        known = {tax: sum(1 for n in all_facts.get(tax, {}) if n in _names(tax)) for tax in SYNONYMS}
        self.taxonomy = max(known, key=known.get)
        self.raw = all_facts.get(self.taxonomy, {})
        self.dei = all_facts.get("dei", {})
        self.syn = SYNONYMS[self.taxonomy]
        self.currency = self._currency()
        self.sic = int(submissions["sic"]) if submissions and str(submissions.get("sic") or "").isdigit() else None
        self.name = (submissions or {}).get("name") or companyfacts.get("entityName")
        self.cik = str(companyfacts.get("cik") or (submissions or {}).get("cik") or "").lstrip("0")
        fys = [r["fy"] for body in self.raw.values() for rows in body["units"].values() for r in rows
               if r.get("form") in FORMS_ANNUAL and r.get("fy")]
        self.first_fy = min(fys) if fys else None
        # files a 20-F / 40-F: its US listing is probably an ADR, so the share count needs a confirmed ADS ratio
        self.foreign_issuer = self.taxonomy == "ifrs-full" or any(
            r.get("form") in ("20-F", "40-F") for body in self.raw.values() for rows in body["units"].values() for r in rows)
        latest = max(((r.get("filed", ""), r.get("accn")) for body in self.raw.values() for rows in body["units"].values()
                      for r in rows if r.get("form") in FORMS_ANNUAL | FORMS_QUARTER), default=("", None))
        self.latest_accn = latest[1]  # the newest filing whose figures are in SEC's data
        self.share_scales: dict[str, int] = {}
        self.share_issue: str | None = None
        self.misses: list[dict] = []
        self._cache: dict = {}
        self.annual_ends = self._annual_ends()
        has_quarters = any(r.get("form") in FORMS_QUARTER for body in self.raw.values()
                           for rows in body["units"].values() for r in rows)
        self.annual_only = not has_quarters
        self.ttm_end = self._ttm_end() if quarters and has_quarters else None
        # the last 4 quarters take the place of the last annual report they overlap (decision 2026-10-05): sums, averages
        # and "previous year" never count the same months twice
        self.ends = (self.annual_ends[:-1] + [self.ttm_end]) if self.ttm_end else list(self.annual_ends)
        self.newer_filing = self._newer_filing(submissions)

    # --- basics -----------------------------------------------------------------------------------------------------

    def _currency(self) -> str:
        for tag in self.syn["revenue"] + self.syn["net"]:
            units = self.raw.get(tag, {}).get("units", {})
            if units:
                return max(units, key=lambda u: len(units[u]))
        return "USD"

    def _unit(self, figure: str) -> str:
        kind = UNIT_KIND.get(figure)
        if kind == "shares":
            return "shares"
        if kind == "per_share":
            return f"{self.currency}/shares"
        return self.currency

    def _share_evidence(self) -> list[list]:
        """The company's own share counts, one list per tag: (period end, filed, value)."""
        out = []
        for tag in list(self.syn["shares"]) + list(EVIDENCE_SHARES):
            rows = [(r["end"], r.get("filed", ""), r["val"]) for r in self._rows(tag, "shares")
                    if r.get("form") in FORMS_ANNUAL | FORMS_QUARTER and r.get("val")]
            if rows:
                out.append(rows)
        return out

    def outstanding_shares(self, not_after: str | None = None) -> dict | None:
        """The share count the company itself reports, newest first: the cover page of the latest filing (all classes added),
        else the latest balance-sheet count. {value, as_of, filed, form, source}. Never the diluted weighted average.
        `not_after`: only counts whose own date is on or before that day (the valuation day)."""
        sources = [("dei:EntityCommonStockSharesOutstanding",
                    self.dei.get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []))]
        for tag in EVIDENCE_SHARES:
            sources.append((f"{self.taxonomy}:{tag}", self._rows(tag, "shares")))
        for name, rows in sources:
            rows = [r for r in rows if r.get("form") in FORMS_ANNUAL | FORMS_QUARTER and r.get("val") and "start" not in r
                    and (not_after is None or r["end"] <= not_after)]
            if not rows:
                continue
            key = max((r.get("filed", ""), r["end"]) for r in rows)
            group = [r for r in rows if (r.get("filed", ""), r["end"]) == key]
            if len({r.get("accn") for r in group}) > 1:
                group = [r for r in group if r.get("accn") == group[0].get("accn")]
            return {"value": float(sum(r["val"] for r in group)), "as_of": key[1], "filed": key[0],
                    "form": group[0].get("form"), "source": name, "classes": len(group)}
        return None

    def classify_events(self, events) -> dict:
        """{day: "split" | "distribution" | "unverified"} for Yahoo's split events, judged by the issuer's share counts."""
        series = self._share_evidence()
        return {day: events_mod.classify_event(series, day, ratio) for day, ratio in events or ()}

    def share_splits(self, events):
        """Drop the events that are verified distributions. Unverified events stay: the share math then withholds the
        figures they would change. The price history itself is never touched."""
        if not events:
            return events
        classes = self.classify_events(events)
        return [(day, ratio) for day, ratio in events if classes.get(day) != "distribution"]

    def _rows(self, tag: str, unit: str) -> list[dict]:
        return self.raw.get(tag, {}).get("units", {}).get(unit, [])

    def _newer_filing(self, submissions: dict | None) -> dict | None:
        """The newest 10-K / 10-Q / 20-F in the filing list when its figures are not in SEC's data yet (roadmap rule 43:
        Coca-Cola, Dow and Visa, 2026-10-09 — their July 10-Qs were filed, the data still ended in March / April)."""
        recent = ((submissions or {}).get("filings") or {}).get("recent") or {}
        last_end = self.ends[-1] if self.ends else None
        for form, accn, report, filed in zip(recent.get("form", []), recent.get("accessionNumber", []),
                                             recent.get("reportDate", []), recent.get("filingDate", [])):
            if form in FORMS_ANNUAL | FORMS_QUARTER:
                if accn != self.latest_accn and last_end and report and report > last_end:
                    return {"form": form, "accn": accn, "report_date": report, "filed": filed}
                return None
        return None

    def _annual_ends(self, limit: int = 6) -> list[str]:
        raw = set()
        for fig in ("revenue", "operating", "net", "op_cash"):
            for tag in self.syn[fig]:
                for r in self._rows(tag, self.currency):
                    if r.get("form") in FORMS_ANNUAL and "start" in r and 350 <= _days(r["start"], r["end"]) <= 380:
                        raw.add(r["end"])
        merged: list[str] = []
        for e in sorted(raw):
            if merged and _days(merged[-1], e) < SAME_DAY:
                merged[-1] = e
            else:
                merged.append(e)
        return merged[-limit:]

    def _ttm_end(self) -> str | None:
        if not self.annual_ends:
            return None
        last = self.annual_ends[-1]
        ends = set()
        for fig in ("revenue", "net", "op_cash"):
            for tag in self.syn[fig]:
                for r in self._rows(tag, self.currency):
                    if r.get("form") in FORMS_QUARTER and "start" in r and _days(last, r["end"]) > SAME_DAY \
                            and abs(_days(last, r["start"]) - 1) < SAME_DAY:
                        ends.add(r["end"])
        return max(ends) if ends else None

    def _best(self, tag: str, unit: str, end: str, forms: set, start: str | None = None,
              duration: tuple[int, int] | None = None, *, exact: bool = False) -> Value | None:
        """The latest-filed fact for this end (± a few days), and this start or duration if given."""
        best = None
        for r in self._rows(tag, unit):
            if r.get("form") not in forms or (exact and end != r["end"]) or abs(_days(end, r["end"])) >= SAME_DAY:
                continue
            if duration is not None:
                if "start" not in r or not duration[0] <= _days(r["start"], r["end"]) <= duration[1]:
                    continue
            elif start is not None:
                if "start" not in r or abs(_days(start, r["start"])) >= SAME_DAY:
                    continue
            elif "start" in r:
                continue  # an instant was asked for
            if best is None or r["filed"] > best["filed"]:
                best = r
        if best is None:
            return None
        return Value(float(best["val"]), tag, best["form"], best.get("accn"), best["end"], best["filed"], start=best.get("start"))

    # --- figures ------------------------------------------------------------------------------------------------------

    def _flow(self, tag: str, unit: str, end: str) -> Value | None:
        if end != self.ttm_end:
            return self._best(tag, unit, end, FORMS_ANNUAL, duration=(350, 380))
        if tag in self.syn["eps"]:
            return self.trailing_per_share()[1]
        parts = self._ttm_parts(tag, unit)
        if not parts:
            return None
        fy, ytd, prev = parts
        return Value(fy.value + ytd.value - prev.value, tag, ytd.form, ytd.accn, end, ytd.filed,
                     ttm={"annual": fy.value, "ytd": ytd.value, "ytd_previous_year": prev.value})

    def _ttm_parts(self, tag, unit):
        end = self.ttm_end
        # TTM = last annual + year-to-date now − the same period a year before
        last = self.annual_ends[-1]
        fy = self._best(tag, unit, last, FORMS_ANNUAL, duration=(350, 380))
        start_now = date.fromordinal(_d(last).toordinal() + 1).isoformat()
        ytd = self._best(tag, unit, end, FORMS_QUARTER, start=start_now)
        if fy is None or ytd is None:
            return None
        prev_end = date.fromordinal(_d(end).toordinal() - _days(self.annual_ends[-2], last)).isoformat() \
            if len(self.annual_ends) >= 2 else None
        prev_start = date.fromordinal(_d(self.annual_ends[-2]).toordinal() + 1).isoformat() \
            if len(self.annual_ends) >= 2 else None
        prev = self._best(tag, unit, prev_end, FORMS_QUARTER, start=prev_start) if prev_end else None
        if prev is None:
            return None
        return fy, ytd, prev

    def trailing_per_share(self, splits=()) -> tuple[Value | None, Value | None]:
        """Return the diluted TTM average and derived EPS. Leave quarter shares for scoring alone."""
        if not self.ttm_end or len(self.annual_ends) < 2:
            return None, None
        fy, prior = self.annual_ends[-1], self.annual_ends[-2]
        if matched_year(fy, 1, self.annual_ends) != prior:
            return None, None
        legs = self._ttm_parts(self.syn["shares"][0], "shares")
        if not legs:
            return None, None
        annual, now, old = legs
        if (annual.start != old.start or annual.end != fy or _days(fy, now.start) != 1
                or now.end != self.ttm_end or not annual.start <= old.end < fy):
            return None, None
        span = _days(old.end, now.end)
        if not 350 <= span <= 380:
            return None, None
        if any(self._same_period(v, v.tag, "shares") != v.value for v in legs):
            return None, None
        counts = [replace(v, value=v.value * (self._share_scale(v) or 1)) for v in legs]
        basis = max(counts, key=lambda v: v.filed)
        normalized = []
        for v in counts:
            factor = share_factor(v, basis, splits)
            if not factor:
                return None, None
            normalized.append(v.value * factor)
        if max(normalized) >= 1.88 * min(normalized):
            return None, None
        weighted = [count * (_days(v.start, v.end) + 1) for count, v in zip(normalized, legs)]
        average = (weighted[0] + weighted[1] - weighted[2]) / span
        if not isfinite(average) or average <= 0:
            return None, None
        shares = replace(now, value=average, filed=basis.filed,
                         start=date.fromordinal(_d(old.end).toordinal() + 1).isoformat())
        # Each numerator must reconcile to the EPS on its *original* share basis.
        profits = []
        for leg in counts:
            reported = self._same_period(leg, self.syn["eps"][0], self._unit("eps"))
            profit = self._eps_profit(leg)
            if not _eps_matches(profit, leg.value, reported):
                return shares, None
            profits.append(profit)
        value = (profits[0] + profits[1] - profits[2]) / average
        if not isfinite(value):
            return shares, None
        eps = replace(shares, tag="derived:common_earnings/weighted_diluted_shares", value=value)
        return shares, eps

    def prior_ttm_intensity(self) -> tuple[str, float] | None:
        """Reconstruct just the comparable TTM, without adding it to the annual series or missing-data queue."""
        if not self.ttm_end:
            return None
        base = matched_year(self.annual_ends[-1], 3, self.annual_ends)
        if not base:
            return None
        prior = matched_year(base, 1, self.annual_ends)
        if not prior:
            return None
        ends = sorted({row["end"] for tag in self.syn["revenue"] for row in self._rows(tag, self.currency)
                       if row.get("form") in FORMS_QUARTER and "start" in row
                       and abs(_days(base, row["start"]) - 1) < SAME_DAY})
        end = matched_year(self.ttm_end, 3, ends)
        if end is None:
            return None
        # _lookup reads the raw tags using the two preceding year ends. No mutation of the live view.
        past = copy(self)
        past.ttm_end, past.annual_ends = end, [prior, base]
        rev, spend = past._lookup("revenue", end), past._lookup("capex", end)
        if not rev or not spend or rev.value <= 0 or rev.end != end or spend.end != end:
            return None
        return end, spend.value / rev.value

    def _shares(self, tag: str, unit: str, end: str) -> Value | None:
        if end != self.ttm_end:
            return self._best(tag, unit, end, FORMS_ANNUAL, duration=(350, 380))
        q = self._best(tag, unit, end, FORMS_QUARTER, duration=(80, 100))  # the latest quarter's diluted average
        if q is None:
            start_now = date.fromordinal(_d(self.annual_ends[-1]).toordinal() + 1).isoformat()
            q = self._best(tag, unit, end, FORMS_QUARTER, start=start_now)
        return q

    def _period_values(self, v, tag, unit):
        if not v.accn or not v.start:
            return set()
        return {row["val"] for row in self._rows(tag, unit)
                if row.get("accn") == v.accn and row.get("start") == v.start and row["end"] == v.end}

    def _same_period(self, v, tag, unit):
        values = self._period_values(v, tag, unit)
        return values.pop() if len(values) == 1 else None

    def _earnings_values(self, v, tag):
        """Same filing only. Reject an unmatched or subsequently revised earnings fact."""
        values = self._period_values(v, tag, self.currency)
        for row in self._rows(tag, self.currency):
            # Proxy compensation tables can repeat rounded profits. They do
            # not amend the statements used to reconcile share units and EPS.
            if row.get("form") in {"DEF 14A", "DEF 14A/A"}:
                continue
            if row.get("start") != v.start or row["end"] != v.end or row.get("accn") == v.accn:
                continue
            if not values or (row.get("filed", "") >= v.filed and row["val"] not in values):
                return {None}
        return values

    def _eps_profit(self, v):
        # An explicit diluted numerator takes precedence even when another
        # figure looks closer to the rounded EPS. Never hide conflicting facts.
        tags = (COMMON_DILUTED, COMMON_BASIC, "NetIncomeLoss") if self.taxonomy == "us-gaap" else self.syn["net"]
        for tag in tags:
            values = self._earnings_values(v, tag)
            if values:
                return values.pop() if len(values) == 1 else None
        return None

    def _income_legs(self, item, end):
        if end != self.ttm_end:
            return (item,)
        parts = self._ttm_parts(item.tag, self.currency)
        if not parts:
            return None
        annual, current, previous = parts
        if (annual.start != previous.start or _days(annual.end, current.start) != 1
                or current.end != end or not 350 <= _days(previous.end, end) <= 380):
            return None
        return parts

    def common_income(self, end):
        """P/E uses profit available to current common shares, without changing the net income series."""
        net = self.annual("net").get(end)
        if net is None:
            return None
        if self.taxonomy != "us-gaap" or net.form == "user":
            return net.value
        legs = self._income_legs(net, end)
        if not legs:
            return None
        common = [self._earnings_values(v, COMMON_BASIC) for v in legs]
        if any(common):
            if any(len(values) != 1 or None in values for values in common):
                return None
            amounts = [values.pop() for values in common]
            if not all(map(isfinite, amounts)):
                return None
            return amounts[0] if len(legs) == 1 else amounts[0] + amounts[1] - amounts[2]
        # Do not substitute consolidated profit for common earnings.
        if net.tag != "NetIncomeLoss" or any(
                self._same_period(v, net.tag, self.currency) != v.value for v in legs):
            return None
        for leg in legs:
            diluted = self._earnings_values(leg, COMMON_DILUTED)
            if diluted and diluted != {leg.value}:
                return None  # different diluted profit, no verified basic common numerator
        return net.value

    def comparison_pretax(self, end):
        """Recover a missing pretax amount only for the comparison's two returns."""
        reported = self._lookup("pretax", end)
        if reported:
            return reported.value
        tax = self._lookup("tax", end)
        if self.taxonomy != "us-gaap" or not tax:
            return None
        legs = self._income_legs(tax, end)
        if not legs:
            return None
        amounts = []
        for leg in legs:
            if self._same_period(leg, tax.tag, self.currency) != leg.value:
                return None
            # Consolidated tax needs consolidated income. Do not add it to
            # common income or to income that includes discontinued operations.
            if any(self._period_values(leg, tag, self.currency) - {0} for tag in (
                    "IncomeLossFromDiscontinuedOperationsNetOfTax", "DiscontinuedOperationIncomeLossNetOfTax")):
                return None
            tag = "ProfitLoss" if self._period_values(leg, "ProfitLoss", self.currency) else "NetIncomeLoss"
            if tag == "NetIncomeLoss" and self._period_values(
                    leg, "NetIncomeLossAttributableToNoncontrollingInterest", self.currency) - {0}:
                return None
            profit = self._same_period(leg, tag, self.currency)
            if profit is None or not isfinite(profit + leg.value):
                return None
            amounts.append(profit + leg.value)
        return amounts[0] if len(legs) == 1 else amounts[0] + amounts[1] - amounts[2]

    def _share_scale(self, v: Value) -> int | None:
        """Use the exact same SEC filing and duration, never TTM earnings for a quarter's average shares."""
        if self.taxonomy != "us-gaap" or v.form == "user":
            return None
        eps = self._same_period(v, "EarningsPerShareDiluted", self._unit("eps"))
        net = self._eps_profit(v)
        if not eps or not net:
            return None
        # This checks the unit only. Keep the original reported precision, not net / rounded EPS.
        for scale in (1, 1000, 1000000):
            if abs(v.value * scale * eps / net - 1) < .01:
                return scale
        return None

    def _share_series(self, series: dict[str, Value]) -> dict[str, Value]:
        """Keep split handling separate. Never guess units from the size of a company."""
        if any(not isfinite(v.value) or v.value <= 0 for v in series.values()):
            self.share_issue = "invalid diluted share count"
            return {}
        scales = {end: self._share_scale(v) for end, v in series.items()}
        changes = {end: k for end, k in scales.items() if k and k != 1}
        checked = {end: replace(v, value=v.value * changes[end]) if end in changes else v
                   for end, v in series.items()}
        counts = [v.value for v in checked.values()]
        # Beyond ordinary splits, quarantine both directions of an unexplained unit discontinuity.
        if (any(max(a, b) >= 100 * min(a, b) for a, b in zip(counts, counts[1:]))
                or (changes and sum(k is not None for k in scales.values()) < 2)):
            self.share_issue = "inconsistent diluted share units, check the original statements"
            return {}
        self.share_scales = changes
        return checked

    def _lookup(self, figure: str, end: str) -> Value | None:
        unit = self._unit(figure)
        forms = FORMS_QUARTER if end == self.ttm_end else FORMS_ANNUAL
        for tag in self.syn[figure]:
            if tag == "MarketableSecurities" and self._best("MarketableSecuritiesNoncurrent", unit, end, forms):
                continue  # with a noncurrent line next to it, `MarketableSecurities` is not the current part
            if figure in INSTANT:
                v = self._best(tag, unit, end, forms)
            elif figure == "shares":
                v = self._shares(tag, unit, end)
            else:
                v = self._flow(tag, unit, end)
            if figure == "capex" and v is not None and v.value < 0:
                continue  # a negative capex is a sign error in SEC's data (Petrobras 2019 in its 2021 20-F): not used, asked instead
            if v is not None:
                return v
        return None

    def annual(self, figure: str) -> dict[str, Value]:
        """{end: Value} for every end looked at; a year with no value is left out and noted in `misses`."""
        if figure in self._cache:
            return self._cache[figure]
        out = {}
        for end in self.ends:
            v = self._lookup(figure, end)
            if v is None and (figure, self.year_label(end)) in self.user_values:
                v = Value(float(self.user_values[(figure, self.year_label(end))]), "user", "user", None, end)
            if v is None:
                self._miss(figure, end, self.syn[figure])
            else:
                out[end] = v
        if figure == "shares":
            out = self._share_series(out)
        self._cache[figure] = out
        return out

    def instant(self, figure: str, end: str) -> Value | None:
        return self.annual(figure).get(end)

    def year_label(self, end: str) -> str:
        """How a year is named to me: '2025' for an annual report, 'TTM 2026-06-28' for the last 4 quarters."""
        return f"TTM {end}" if end == self.ttm_end else end[:4]

    def _miss(self, figure: str, end: str, tried: list[str]) -> None:
        key = (figure, end)
        if key not in {(m["figure"], m["end"]) for m in self.misses}:
            self.misses.append({"figure": figure, "end": end, "year": self.year_label(end), "names_tried": list(tried)})

    # --- liquid assets and debt ------------------------------------------------------------------------------------------

    def liquid(self) -> dict[str, Value]:
        """Cash + short-term investments + current marketable securities — the parts are added, not alternatives.
        A part never reported is not held. A part reported the year before but missing this year is still counted as not
        held, but noted in `liquid_gaps` and `misses` (decision 2026-10-05: computed + a data check + the ledger).
        Without cash the total is not computed."""
        if "liquid" in self._cache:
            return self._cache["liquid"]
        cash, sti, ms = self.annual("cash"), self.annual("short_term_investments"), self.annual("marketable_securities")
        partial = self.annual("short_term_investments_partial")
        out = {}
        self.liquid_gaps: dict[str, list[str]] = {}
        for i, e in enumerate(self.ends):
            if e not in cash:
                continue
            parts = {cash[e].tag: cash[e].value}
            for src in (sti, ms):
                if e in src:
                    parts[src[e].tag] = src[e].value
            if e not in sti and e in partial and (e not in ms or ms[e].tag == "MarketableSecurities"):
                # the current debt securities stand in for the missing short-term investments line; a plain
                # `MarketableSecurities` next to them is not that line (Intel 2026: 250 m of equity, the 16.9 bn short-term
                # investments only as `AvailableForSaleSecuritiesDebtSecuritiesCurrent`; roadmap rule 44)
                parts.pop("MarketableSecurities", None)
                parts[partial[e].tag] = partial[e].value
            if i:
                prev = self.ends[i - 1]
                for figure, src in (("short_term_investments", sti), ("marketable_securities", ms)):
                    if prev in src and src[prev].value and e not in src:
                        self.liquid_gaps.setdefault(e, []).append(figure)
            out[e] = Value(sum(parts.values()), "+".join(parts), cash[e].form, cash[e].accn, e, cash[e].filed, parts)
        self._cache["liquid"] = out
        return out

    def debt(self) -> dict[str, "Debt"]:
        """Resolve all candidates on the same balance date. Unresolved scope is a gap, never a zero."""
        if "debt" in self._cache:
            return self._cache["debt"]
        out = {}
        self.debt_assumed: list[str] = []
        self.debt_issues: dict[str, str] = {}
        for e in self.ends:
            forms = FORMS_QUARTER if e == self.ttm_end else FORMS_ANNUAL
            rows = {n: v for n in debt_balance_names(self.taxonomy)
                    if (v := self._best(n, self.currency, e, forms, exact=True)) is not None}
            cands = []
            for groups in (DEBT_GROUPS[self.taxonomy], DEBT_LAST_RESORT[self.taxonomy]):
                if cands:
                    break
                for names, short_in, need_all in groups:
                    found = {n: rows[n] for n in names if n in rows}
                    if found and (len(found) == len(names) or not need_all):
                        cands.append((found, short_in))
            if not cands and ("debt", self.year_label(e)) in self.user_values:
                v = float(self.user_values[("debt", self.year_label(e))])
                out[e] = Debt(v, "user", "user", None, e, parts={"user": v})
                continue
            if cands:
                try:
                    out[e] = self._resolve_debt(cands, rows, e)
                    continue
                except DebtConflict as exc:
                    self.debt_issues[e] = str(exc)
            elif any(rows[n].value for n in FINANCE_LEASES if n in rows):
                self.debt_issues[e] = "finance leases reported without complete borrowing coverage"
            else:
                zero = self._debt_zero(e, forms)
                if zero is not None:
                    out[e] = zero
                    if zero.assumed:
                        self.debt_assumed.append(e)
                    continue
            self._miss("debt", e, sorted(debt_balance_names(self.taxonomy)))
        self._cache["debt"] = out
        return out

    def _resolve_debt(self, cands, rows, end: str) -> "Debt":
        choices = []
        for found, short_in in cands:
            parts = {n: v.value for n, v in found.items()}
            if not short_in:
                for n in SHORT_TERM_DEBT[self.taxonomy]:
                    if n in rows:
                        parts[n] = rows[n].value
                        break
            parts, checked = self._current_check(parts, rows)
            if not checked and DEBT_CURRENT_TOTAL[self.taxonomy] not in rows:
                parts, checked = self._short_includes_current(parts)
            choices.append((parts, checked))
        if self.taxonomy == "us-gaap":
            choices = _finance_coverage(choices, rows)
        parts, checked = choices[0]
        totals = [sum(p.values()) for p, _ in choices]
        disagree = len(totals) > 1 and max(totals) > 1.25 * min(totals)
        first = rows[next(iter(parts))]
        return Debt(totals[0], "+".join(parts), first.form, first.accn, end, first.filed, parts,
                    candidates=totals, disagree=disagree, checked=checked)

    def _current_check(self, parts: dict, rows: dict) -> tuple[dict, str]:
        """Checks the current side of a long-term + current pair against the balance sheet's current-debt total (synonyms
        `DEBT_CURRENT_TOTAL`). Off by more than 1%: the long-term part + that total. Returns (parts, a note or '')."""
        total_name = DEBT_CURRENT_TOTAL[self.taxonomy]
        pair = next(((lt, cur) for lt, cur in DEBT_PAIRS[self.taxonomy] if lt in parts and cur in parts), None)
        if total_name is None or pair is None:
            return parts, ""
        total = rows.get(total_name)
        if total is None or total.value <= 0:
            return parts, ""
        current = sum(v for n, v in parts.items() if n != pair[0])
        if abs(current - total.value) <= 0.01 * total.value:
            return parts, ""
        note = (f"current debt {current/1e9:.2f} bn ({' + '.join(n for n in parts if n != pair[0])}) ≠ the balance sheet's "
                f"{total_name} {total.value/1e9:.2f} bn: {total_name} used")
        return {pair[0]: parts[pair[0]], total_name: total.value}, note

    def _short_includes_current(self, parts: dict) -> tuple[dict, str]:
        """IBM (the auditor's dispute of 2026-12-13, again in the live test): its `ShortTermBorrowings` ("Short-term debt")
        already holds the current maturities that the pair's current part also holds (TTM 2026-09-30: 7.013 vs 7.009 bn).
        When the short-term figure is at least the current part and within 1% of it, the current part is not added again.
        Returns (parts, a note or '')."""
        pair = next(((lt, cur) for lt, cur in DEBT_PAIRS[self.taxonomy] if lt in parts and cur in parts), None)
        short = next((n for n in SHORT_TERM_DEBT[self.taxonomy] if n in parts), None)
        if pair is None or short is None:
            return parts, ""
        cur, st = parts[pair[1]], parts[short]
        if not (cur > 0 and st >= cur and st - cur <= 0.01 * st):
            return parts, ""
        note = (f"{short} {st/1e9:.2f} bn already includes the current part {pair[1]} {cur/1e9:.2f} bn: counted once")
        return {n: v for n, v in parts.items() if n != pair[1]}, note

    def _debt_zero(self, end: str, forms) -> "Debt | None":
        """Debt of 0 for an end with no complete debt group, or None (roadmap section 3, "A company with no debt").
        Zero when every part of a group that was found is zero, or when nothing in the debt-balance names has a value other
        than zero in the 12 months up to `end`, interest expense (if any) is at most 1% of revenue, and cash and revenue exist."""
        unit = self.currency
        for names, _, _ in DEBT_GROUPS[self.taxonomy]:
            found = [self._best(n, unit, end, forms, exact=True) for n in names]
            found = [v for v in found if v is not None]
            if found and all(v.value == 0 for v in found):
                return Debt(0.0, "+".join(v.tag for v in found), found[0].form, found[0].accn, end, found[0].filed,
                            {v.tag: 0.0 for v in found})
        since = date.fromordinal(_d(end).toordinal() - 365).isoformat()
        for tag in debt_balance_names(self.taxonomy):
            for rows in self.raw.get(tag, {}).get("units", {}).values():
                if any(r.get("val") and since < r.get("end", "") <= end for r in rows):
                    return None
        revenue, cash = self._lookup("revenue", end), self._lookup("cash", end)
        if revenue is None or cash is None:
            return None
        interest = self._lookup("interest", end)
        if interest is not None and revenue.value and interest.value > 0.01 * revenue.value:
            return None
        return Debt(0.0, "assumed", "assumed", None, end, "", {"assumed": 0.0}, assumed=True)


@dataclass
class Debt(Value):
    candidates: list = field(default_factory=list)
    disagree: bool = False
    assumed: bool = False  # counted as 0 because nothing is reported (a company with no debt)
    checked: str = ""      # the current side was corrected: the balance sheet's current-debt total, or counted once (why)


def _names(taxonomy: str) -> set[str]:
    from shared.sec.synonyms import all_names

    return all_names(taxonomy)


class DebtConflict(ValueError):
    """The same balance date has incompatible or incomplete debt coverage."""


def _finance_coverage(choices, rows):
    """Prefer explicit inclusive balances. Reconcile separate financing only against exclusive balances."""
    total, current, noncurrent = FINANCE_LEASES
    lease = {n: rows[n].value for n in FINANCE_LEASES if n in rows}
    if any(not isfinite(v) or v < 0 for v in lease.values()) or any(
            not isfinite(v) or v < 0 for p, _ in choices for v in p.values()):
        raise DebtConflict("invalid borrowing or finance lease liability")
    if total in lease:
        if current in lease and noncurrent in lease and not isclose(
                lease[total], lease[current] + lease[noncurrent], rel_tol=.01):
            raise DebtConflict("finance lease total and components disagree")
        if any(v > lease[total] for v in lease.values()):
            raise DebtConflict("finance lease component exceeds total")
        lease_parts = {total: lease[total]}
    elif current in lease and noncurrent in lease:
        lease_parts = lease
    else:
        lease_parts = {}

    wide, narrow = [], []
    for p, note in choices:
        inclusive = any(n in p for n in (INCLUSIVE_LT, INCLUSIVE_TOTAL, INCLUSIVE_DEBT))
        (wide if inclusive else narrow).append((p, note))
    if wide:
        amount = sum(wide[0][0].values())
        if any(not isclose(sum(p.values()), amount, rel_tol=.01) for p, _ in wide):
            raise DebtConflict("lease-inclusive debt candidates disagree")
        if amount < sum(lease_parts.values()) or amount < max(lease.values(), default=0):
            raise DebtConflict("lease-inclusive debt below reported finance leases")
        # A later comparative balance can supersede the original filing (GE). Never add a
        # lease to a balance which already includes it, even if both disclosures exist.
        for p, _ in narrow:
            if rows[next(iter(p))].filed < rows[next(iter(wide[0][0]))].filed:
                continue
            if "DebtCurrent" in p:
                if sum(p.values()) > amount * 1.01:
                    raise DebtConflict("debt candidates disagree: current and noncurrent exceed inclusive balance")
                continue
            if not ("LongTermDebt" in p or "LongTermDebtNoncurrent" in p):
                continue
            expected = sum(p.values()) + sum(lease_parts.values())
            if (expected > amount or lease_parts) and not isclose(expected, amount, rel_tol=.01):
                raise DebtConflict(f"debt candidates disagree: inclusive {amount:g}, components {expected:g}")
        if narrow and not lease and sum(narrow[0][0].values()) == amount:
            return narrow + wide  # preserve the current-maturity check when equivalent
        return wide  # narrower disclosures have a different scope, not comparable totals

    if lease and not lease_parts:
        raise DebtConflict("incomplete finance lease split")
    if lease_parts and sum(lease_parts.values()):
        normalized = []
        for p, note in narrow:
            if "DebtCurrent" in p:
                # The balance-sheet current total can already contain the current lease.
                # Require the exclusive current bucket to prove which scope applies.
                if "LongTermDebtCurrent" not in rows or current not in lease:
                    continue
                base = rows["LongTermDebtCurrent"].value + next(
                    (rows[n].value for n in SHORT_TERM_DEBT["us-gaap"] if n in rows), 0)
                if isclose(p["DebtCurrent"], base + lease[current], rel_tol=1e-9) and noncurrent in lease:
                    normalized.append(({**p, noncurrent: lease[noncurrent]}, note))
                elif isclose(p["DebtCurrent"], base, rel_tol=1e-9):
                    normalized.append(({**p, **lease_parts}, note))
            else:
                normalized.append(({**p, **lease_parts}, note))
        if not normalized:
            raise DebtConflict("cannot isolate finance leases within current debt")
        narrow = normalized
    # A single LongTermDebt item can describe a subset (Pfizer). A larger unexplained
    # amount than the complete balance-sheet pair is an unresolved conflict.
    amount = sum(narrow[0][0].values())
    if any(sum(p.values()) > amount * 1.01 and "LongTermDebt" in p for p, _ in narrow[1:]):
        raise DebtConflict("debt candidates disagree: aggregate exceeds balance-sheet components")
    return narrow
