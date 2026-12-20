"""Agent 3's AI parts (roadmap section 3, "Agent 3's AI parts — how phase 2 builds them"):

    why answers (a quote for every ❌ and every flag) · the first thesis · the thesis check · the drop-alert check ·
    the auditor's checks · the sell suggestion

The AI never produces figures; code checks first: every quote must appear in the filing word for word, or the answer is
not shown as a fact. The AI parts never stop the numbers: on any AI failure the card still gets its numbers and says so.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field

from agents.analysis import our_figures, sell
from shared import ai, auditor, config
from shared.ai import parse_json  # noqa: F401 — moved to shared.ai in phase 4 (the Eye needs it too)
from shared.sec import FORMS_QUARTER, filing

KINDS = ("company_specific", "general_risk")
STATUSES = ("intact", "broken", "watch")
MAX_ITEMS = 12

MEASURE_TERMS = {
    "revenue_growth_3y": ["revenue"], "margin_stability": ["gross margin", "gross profit"],
    "operating_margin": ["operating income", "income from operations", "operating margin"],
    "capital_return": ["return on", "impairment", "goodwill", "property and equipment", "capital expenditures"],
    "cash_conversion": ["operating activities", "working capital", "income taxes", "cash flows"],
    "interest_cover": ["interest expense"], "debt_years": ["senior notes", "debt", "borrowings"],
    "share_count": ["repurchase", "shares outstanding", "stock split", "dilut"],
    "gross_profit_growth": ["gross profit", "gross margin"], "cash_runway": ["liquidity", "cash and cash equivalents"],
    "debt": ["senior notes", "debt", "borrowings", "credit facility"], "dividend_cover": ["dividend"],
}
FLAG_TERMS = {
    "one_off": ["gain on", "one-time", "settlement", "non-recurring", "tax", "impairment", "sale of"],
    "data_check": ["debt", "senior notes", "cash and cash equivalents", "marketable securities", "stock split", "shares"],
    "borderline": ["dividend", "margin", "capital expenditures"],
    "free_cash_negative": ["operating activities", "capital expenditures", "purchases of property"],
    "capex_rising": ["capital expenditures", "purchases of property", "property and equipment", "data center", "capacity"],
}

WHY_SYSTEM = """You help a long-term stock investor understand one company's numbers. You are given items (a weak measure or a
flag, with our own figures in `what`) and excerpts of the company's own filing. For each item answer in at most two plain
sentences WHY, using only the excerpts, and copy the sentence from the excerpts that supports your answer as `quote`, word for
word; if one sentence is not enough, copy at most two, separated by " | ".
Say only what your quote says: every cause, event, figure and date in `answer` must be in the quote, except the item's own
figures from `what`, which you may repeat. Leave out anything the quote does not show.
If the excerpts do not explain the item, say so in `answer` and leave `quote` empty.
`kind`: "company_specific" if the quote describes a real event or fact of THIS company; "general_risk" if it is a general
risk sentence any company could write.
Answer with JSON only: a list of {"id": "<item id>", "answer": "...", "quote": "...", "kind": "company_specific"|"general_risk"}."""

THESIS_SYSTEM = """You write the investment thesis of one company for a long-term investor, in plain English, from the numbers
and the excerpts you are given. Answer with JSON only:
{"moat": {"customer": "consumers" | "businesses" | "governments" | "mixed",
          "kind": "brand" | "switching_cost" | "network" | "cost_advantage" | "scale" | "licence" | "technology" | "none",
          "why": "one sentence: why a rival cannot easily take these customers",
          "quote": "one or two sentences from the excerpts, word for word, that show it; empty when the kind is none"},
 "reasons": ["why it is owned", ...at most 3],
 "breaks": ["a thing that would break the thesis", exactly 3]}
The moat: ask yourself how you would like to compete with this business if you had ample money and good people. Pick the one
kind that fits best. High margins or fast growth are not a moat by themselves: the moat is the reason they last. If the excerpts
show nothing that keeps customers in or rivals out, answer "none"; do not guess.
Each break must be something an investor could see happen in a later filing (a measure turning, a segment shrinking, debt
rising past a level), not a vague worry. At least one break says how the moat could wear away (a rival copies it, customers
switch, technology or rules change, margins fall toward the rest of the industry), with a measurable sign where you can (for
example "gross margin below 60% two years running"). When the kind is "none", that break watches the margin and the market
share against rivals."""

# The moat (roadmap 10.6, B1): fixed value lists, the same as the database's (step 14).
MOAT_CUSTOMERS = ("consumers", "businesses", "governments", "mixed")
MOAT_KINDS = ("brand", "switching_cost", "network", "cost_advantage", "scale", "licence", "technology", "none")
# The words that pick the annual report's paragraphs for the moat (its business and competition sections).
MOAT_TERMS = ["competition", "competitive", "compete", "brand", "trademark", "patent", "customers", "switching", "market share",
              "retention", "renewal", "migration", "installed base", "network effects", "integrated"]

CHECK_SYSTEM = """You check whether a company's thesis is still true after its newest filing. You are given the thesis (why it
is owned and 3 things that would break it), my later notes, the new numbers, and excerpts. Answer with JSON only:
{"status": "intact" | "broken" | "watch", "point": <1, 2 or 3: the break that happened, or null>, "reason": "one or two
sentences", "quote": "the sentence from the excerpts that shows it, word for word, or empty"}
`broken` only when one of the 3 things really happened and you can quote it. When unsure, answer "watch".
NEW NUMBERS are current: where the thesis states an older figure or says a figure could not be computed, use NEW NUMBERS.
A number of another scope, period or unit than the thesis claim is not a reason for "watch" or "broken" (SCOPE RULE below)."""

SCOPE = auditor.scope_rule()   # the one shared text (shared/auditor/cards/scope.md); the auditor cards carry it too
CHECK_SYSTEM += "\n\n" + SCOPE

DROP_SYSTEM = """A stock I follow fell sharply. Using the thesis and the excerpts of its latest filing (and news, if any is given),
say whether the thesis is still true. Answer with JSON only:
{"status": "intact" | "broken" | "watch", "reason": "one or two sentences", "quote": "word for word from the filing, or empty"}
News alone can only ever mean "watch". When unsure, answer "watch"."""
DROP_SYSTEM += "\n\n" + SCOPE


class AIFormatError(Exception):
    """The model's answer could not be used (not JSON, or the wrong shape) even after one more try."""


@dataclass
class Why:
    id: str
    what: str
    answer: str
    quote: str
    kind: str | None
    verified: bool


@dataclass
class Context:
    ticker: str
    company: str
    in_portfolio: bool = False
    first: bool = True                      # no earlier fundamental entry
    grades: list = field(default_factory=list)   # earlier entries' grades, oldest first
    previous_thesis: str | None = None
    previous_thesis_date: str | None = None
    previous_thesis_status: str = "intact"  # the last audited status of the current thesis; a new thesis counts as intact
    filing: str | None = None               # the filing the figures come from (named in a sell suggestion)
    notes: list = field(default_factory=list)    # my notes since that thesis
    run: object = None
    stock_id: int | None = None
    rng: random.Random = field(default_factory=random.Random)
    model: str | None = None                # a one-off model for the strong job (/analyze KO opus-5.5)
    news: list | None = None
    models: list = field(default_factory=list)   # provider:model that really answered, in order
    full_audit: bool = False               # explicit /analyze TICKER --audit
    no_fallback: bool = False               # the strong-model test: no other model may answer instead


@dataclass
class AIPart:
    why: list = field(default_factory=list)
    thesis: dict | None = None              # {"moat": {...}, "reasons": [...], "breaks": [...]} written now
    thesis_status: str | None = None
    check: dict | None = None               # {"status", "point", "reason", "quote"} of the thesis check
    audits: list = field(default_factory=list)
    unverified: bool = False
    sell: dict | None = None                # {"trigger", "text", "status": "sent"|"held"}
    notes: list = field(default_factory=list)

    audit_reason: str = "no_ai"
    company_audit: str = "skipped"
    moat_reason: str | None = None
    annual_audit: auditor.AuditResult | None = None
    annual_filing: str | None = None
    annual_excerpts: int | None = None

    @property
    def thesis_stage(self):
        return "new" if self.thesis else "review" if self.check else None

    def lines(self) -> list[str]:
        out = list(self.notes)
        if self.thesis:
            out.append("New thesis. No later-period review yet.")
        out.append(f"Company AI audit: {self.company_audit} ({self.audit_reason}).")
        if self.moat_reason:
            out.append(f"Moat evidence: {self.moat_reason}.")
        if self.unverified:  # only the items that count against the entry: a failed moat item never does
            out.append("UNVERIFIED: the auditor disagrees — " + "; ".join(
                f"{a.audit}: " + ", ".join(f"{i['id']} ({i['reason']})" for i in _real_fails(a)) for a in self.audits
                if _real_fails(a)))
        elif any(a.result == "not_found" for a in self.audits):
            out.append("The auditor could not confirm everything (see the card's audit lines).")
        if self.check and self.check.get("kept"):
            out.append(f"Thesis {self.check['status']} (kept): the model said {self.check['model_status']}, not confirmed by the "
                       f"auditor ({self.check['audit']}); its reason stays on the card as unverified.")
        elif self.check and self.check["status"] != "intact":
            mark = "" if self.check.get("verified") else " (reason not verified by the auditor)"
            out.append(f"Thesis {self.check['status']}{mark}: {self.check['reason']}")
        return out


# --- talking to the model --------------------------------------------------------------------------------------------------

def ask_json(job: str, system: str, prompt: str, check, ctx: Context):
    """One call; a second try (told what was wrong) when the answer is not usable. `check(data)` raises ValueError."""
    problem = None
    for _ in range(2):
        text = prompt if problem is None else prompt + f"\n\nYour previous answer could not be used ({problem}). Answer again, JSON only."
        reply = ai.call(job, text, system=system, run=ctx.run, stock_id=ctx.stock_id, model=ctx.model if job == "strong" else None,
                        only_first=ctx.no_fallback)
        ctx.models.append(f"{reply.provider}:{reply.model}")
        try:
            data = parse_json(reply.text)
            check(data)
            return data
        except (ValueError, KeyError, TypeError) as exc:  # json.JSONDecodeError is a ValueError
            problem = str(exc)
    raise AIFormatError(problem or "unusable answer")


# What each measure means, next to its name in the prompt: the model read `capital_return` as cash paid to shareholders
# (NVDA, KO in the acceptance test) — it is the return on the money invested in the business (roadmap section 3).
MEANING = {
    "revenue_growth_3y": "average yearly revenue growth over 3 years (0.10 = 10% a year)",
    "margin_stability": "latest gross margin against earlier years, in percentage points (the worse of two comparisons)",
    "operating_margin": "operating profit ÷ revenue (0.30 = 30%)",
    "capital_return": "return on the capital invested in the business (operating profit after tax ÷ capital used); "
                      "NOT cash paid to shareholders",
    "cash_conversion": "free cash ÷ net profit, over 3 years",
    "interest_cover": "operating profit ÷ interest expense",
    "debt_years": "net debt ÷ free cash (3-year average): years to pay the debt",
    "share_count": "total change in the share count over 5 years (-0.03 = 3% fewer shares in all)",
    "gross_profit_growth": "average yearly gross-profit growth over 3 years",
    "cash_runway": "liquid assets ÷ yearly cash burn: years the cash lasts",
    "dividend_cover": "free cash against dividends paid, over 5 years",
    "debt": "debt overall (interest cover and debt years together)",
    "capital_intensity": "capital spending ÷ revenue in the latest year (0.10 = 10%); information only, no mark, not in the grade",
    "capital_return_tangible": "capital return with goodwill and other intangibles taken out of the capital (0.30 = 30%); much "
                               "higher than capital_return means acquisitions or brands carry the books; information only, no mark",
}


def _facts_block(r) -> str:
    """One line per measure, with what it means. A mark with no single value is the mark itself (`debt: good, decisive`);
    a measure with neither a value nor a mark stays `not_computed`."""
    rows = []
    for name, m in r.measures.items():
        decisive = ", decisive" if m["decisive"] else ""
        meaning = f" — {MEANING[name]}" if name in MEANING else ""
        if m.get("info_only"):
            value = "not_computed" if m["value"] is None else m["value"]
            change = f"; {m['change_3y']:+.1f} points in 3 years" if m.get("change_3y") is not None else ""
            rows.append(f"{name}: {value} (no mark{change}){meaning}")
        elif m["value"] is None and m["mark"]:
            rows.append(f"{name}: {m['mark']}{decisive}{meaning}")
        elif m["value"] is None:
            rows.append(f"{name}: not_computed{meaning}")
        else:
            rows.append(f"{name}: {m['value']} ({m['mark'] or 'not_computed'}{decisive}){meaning}")
    return "\n".join(rows)


def _excerpts(text: str, terms: list[str]) -> str:
    cfg = config.settings().get("ai") or {}
    return "\n---\n".join(filing.excerpts(text, terms, cfg.get("excerpt_chars", 12000)))


# --- why answers -----------------------------------------------------------------------------------------------------------

def why_items(r) -> list[dict]:
    items = []
    for name, m in r.measures.items():
        if m["mark"] == "weak":
            items.append({"id": f"M:{name}", "what": f"measure {name} is weak (value {m['value']}; {m.get('note') or 'no note'})",
                          "terms": MEASURE_TERMS.get(name, [])})
    for code, f in open_flags(r):
        if f["flag"] in ("borderline", "stale_data", "finance_arm"):  # nothing in the filing explains these (roadmap, rules 23, 43 and 49)
            continue
        items.append({"id": code, "what": f"flag {f['flag']}: {f['detail']}", "terms": FLAG_TERMS.get(f["flag"], [])})
    return items[:MAX_ITEMS]


def open_flags(r) -> list[tuple[str, dict]]:
    """(code, flag) of the warnings still open: the ones I closed are not asked about again."""
    codes = getattr(r, "codes", None) or [f"U{i}" for i in range(1, len(r.flags) + 1)]
    closed = getattr(r, "closed", set())
    return [(c, f) for c, f in zip(codes, r.flags) if c not in closed]


def ask_why(r, text: str, ctx: Context) -> list[Why]:
    items = why_items(r)
    if not items:
        return []
    terms = sorted({t for i in items for t in i["terms"]})
    prompt = (f"Company: {ctx.company} ({ctx.ticker}), type {r.lynch_type}, grade {r.grade}.\nITEMS:\n"
              + json.dumps([{"id": i["id"], "what": i["what"]} for i in items], ensure_ascii=False, indent=1)
              + "\n\nFILING EXCERPTS:\n" + _excerpts(text, terms))

    def check(data):
        if not isinstance(data, list):
            raise ValueError("expected a list")

    answers = {str(a.get("id")): a for a in ask_json("strong", WHY_SYSTEM, prompt, check, ctx) if isinstance(a, dict)}
    min_chars = (config.settings().get("ai") or {}).get("min_quote_chars", 20)
    out = []
    for i in items:
        a = answers.get(i["id"], {})
        quote, kind = (a.get("quote") or "").strip(), a.get("kind")
        verified = bool(quote) and filing.quote_ok(text, quote, min_chars)  # up to two sentences, " | " (roadmap rule 47)
        out.append(Why(i["id"], i["what"], (a.get("answer") or "").strip() if verified else "no verified quote — not shown as a fact",
                       quote if verified else "", kind if verified and kind in KINDS else None, verified))
    return out


# --- the thesis ------------------------------------------------------------------------------------------------------------

def moat_excerpts(annual):
    budget = (config.settings().get("ai") or {}).get("excerpt_chars", 12000) // 2
    return filing.excerpts(annual["text"], MOAT_TERMS, budget)


def first_thesis(r, why: list[Why], text: str, ctx: Context, annual: dict | None = None) -> dict:
    """`annual`: the last annual report ({"text", "label"}) when the newest filing is a quarter; the moat is read from it."""
    prompt = (f"Company: {ctx.company} ({ctx.ticker}). Lynch type {r.lynch_type}, grade {r.grade}.\nNUMBERS:\n{_facts_block(r)}\n"
              "WHY ANSWERS:\n" + "\n".join(f"- {w.what}: {w.answer}" for w in why if w.verified)
              + "\n\nFILING EXCERPTS:\n" + _excerpts(text, ["we sell", "our customers", "segment", "revenue", "competition", "products",
                                                       "competitive", "brand", "patent"]))
    if annual:
        prompt += (f"\n\nANNUAL REPORT EXCERPTS ({annual['label']}; the newest filing above is a quarterly report, so take the "
                   "moat's quote from these):\n" + "\n---\n".join(moat_excerpts(annual)))

    def check(d):
        if not (isinstance(d.get("reasons"), list) and 1 <= len(d["reasons"]) <= 3 and all(isinstance(x, str) and x.strip() for x in d["reasons"])):
            raise ValueError("`reasons` must be 1 to 3 sentences")
        if not (isinstance(d.get("breaks"), list) and len(d["breaks"]) == 3 and all(isinstance(x, str) and x.strip() for x in d["breaks"])):
            raise ValueError("`breaks` must be exactly 3 sentences")
        m = d.get("moat")
        if not isinstance(m, dict):
            raise ValueError("`moat` must be an object")
        if m.get("customer") not in MOAT_CUSTOMERS:
            raise ValueError("`moat.customer` must be one of " + ", ".join(MOAT_CUSTOMERS))
        if m.get("kind") not in MOAT_KINDS:
            raise ValueError("`moat.kind` must be one of " + ", ".join(MOAT_KINDS))
        if not (isinstance(m.get("why"), str) and m["why"].strip()):
            raise ValueError("`moat.why` must be one sentence")
        if not isinstance(m.get("quote", ""), str):
            raise ValueError("`moat.quote` must be text")

    data = ask_json("strong", THESIS_SYSTEM, prompt, check, ctx)
    moat = moat_of(r, data["moat"], text, annual)
    if moat["status"] == "none":
        moat["gap"] = ("no_claim" if moat["kind"] == "none" else
                       "quote_mismatch" if data["moat"].get("quote", "").strip() else "no_quote")
    return {"moat": moat,
            "reasons": [x.strip() for x in data["reasons"]], "breaks": [x.strip() for x in data["breaks"]]}


def figures_show_moat(r) -> bool:
    """The figures agree with a moat: capital return good, or operating margin good and stable (roadmap 10.6, B1)."""
    mark = lambda name: (r.measures.get(name) or {}).get("mark")
    return mark("capital_return") == "good" or (mark("operating_margin") == "good" and mark("margin_stability") == "good")


def moat_of(r, m: dict, text: str, annual: dict | None = None) -> dict:
    """The model's moat with its status: `shown` (the quote is in the filing and the figures agree), `claimed` (the quote is
    there, the figures do not agree) or `none` (no moat named, or its quote is not in the filing). The quote is looked for in
    the newest filing first, then in the annual report when one was given; a quote found there carries `source` (its label)."""
    kind, quote = m["kind"], (m.get("quote") or "").strip()
    min_chars = (config.settings().get("ai") or {}).get("min_quote_chars", 20)
    in_newest = kind != "none" and bool(quote) and filing.quote_ok(text, quote, min_chars)
    in_annual = (not in_newest and kind != "none" and bool(quote) and annual is not None
                 and filing.quote_ok(annual["text"], quote, min_chars))
    verified = in_newest or in_annual
    status = "none" if not verified else ("shown" if figures_show_moat(r) else "claimed")
    out = {"customer": m["customer"], "kind": kind, "why": m["why"].strip(), "quote": quote if verified else "", "status": status}
    if in_annual:
        out["source"] = annual["label"]
    return out


def moat_line(m: dict) -> str:
    """One line for the card and the analysis message."""
    said = {"shown": "shown in the filing and the figures", "claimed": "claimed in the filing, not seen in the figures",
            "none": "no moat shown" if m.get("kind") == "none" else
                    "quote rejected by the auditor" if m.get("rejected") else "no quote found in the filing"}.get(m.get("status"))
    return f"{m.get('kind')} · customers: {m.get('customer')}" + (f" · {said}" if said else "") + f" — {m.get('why', '')}"


def thesis_text(t: dict) -> str:
    moat = ""
    if t.get("moat"):
        m = t["moat"]
        where = f" ({m['source']})" if m.get("source") else ""
        moat = f"Moat: {moat_line(m)}\n" + (f'Evidence{where}: "{m["quote"]}"\n' if m.get("quote") else "")
        if m.get("rejected_quote"):
            src = f" ({m['rejected_source']})" if m.get("rejected_source") else ""
            why = f" — auditor: {m['rejected_reason']}" if m.get("rejected_reason") else ""
            moat += f'Rejected quote{src}: "{m["rejected_quote"]}"{why}\n'
    return (moat + "Why it is owned:\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(t["reasons"], 1))
            + "\nWhat would break it:\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(t["breaks"], 1)))


def thesis_check(r, why: list[Why], text: str, ctx: Context) -> dict:
    prompt = (f"Company: {ctx.company} ({ctx.ticker}). Newest grade {r.grade}, type {r.lynch_type}.\nTHESIS:\n{ctx.previous_thesis}\n"
              "MY LATER NOTES:\n" + ("\n".join(ctx.notes) or "(none)") + f"\nNEW NUMBERS:\n{_facts_block(r)}\n"
              "WHY ANSWERS:\n" + "\n".join(f"- {w.what}: {w.answer}" for w in why if w.verified)
              + "\n\nFILING EXCERPTS:\n" + _excerpts(text, ["risk", "revenue", "debt", "decline", "decrease", "customers"]))

    def check(d):
        if d.get("status") not in STATUSES:
            raise ValueError("`status` must be intact, broken or watch")

    d = ask_json("strong", CHECK_SYSTEM, prompt, check, ctx)
    status, quote = d["status"], (d.get("quote") or "").strip()
    reason = (d.get("reason") or "").strip()
    min_chars = (config.settings().get("ai") or {}).get("min_quote_chars", 20)
    if status == "broken" and not (quote and filing.quote_in(text, quote, min_chars)):
        # a thesis is never declared broken without evidence from the filing (and a sell suggestion rests on it)
        status, reason = "watch", f"the model said broken but gave no verified quote ({reason})"
        quote = ""
    point = d.get("point") if d.get("point") in (1, 2, 3) else None
    return {"status": status, "point": point, "reason": reason, "quote": quote if filing.quote_in(text, quote, min_chars) else ""}


STATUS_ORDER = {"intact": 0, "watch": 1, "broken": 2}
HANDLED_APART = {"moat", "thesis_check"}  # audited items with their own consequence; never counted as a card-level fail


def thesis_check_item(check: dict | None) -> dict | None:
    """The thesis check's reason as an item of the reading audit (owner decision 2026-12-19, WMT pilot)."""
    if not check or not (check.get("reason") or "").strip():
        return None
    return {"id": "thesis_check", "kind": "thesis_check", "quote": check.get("quote") or "",
            "claim": f"thesis {check['status']}: {check['reason'].strip()}",
            "what": "A later review's reason for the thesis status. Check it against the filing in the SAME scope, period and unit.",
            "terms": []}


def check_verdict(res) -> str:
    """What the reading audit said about the thesis check: pass / fail / not_found, or not_run / error."""
    if res is None:
        return "not_run"
    if res.error:
        return "error"
    return next((i["verdict"] for i in res.items if i["id"] == "thesis_check"), "not_run")


def gate_check(check: dict, verdict: str, baseline: str = "intact") -> dict:
    """The status the entry keeps. Without a passing reading audit, preserve the last audited status in both directions.
    A new thesis starts intact; the model's own answer remains on the card as its audit trail."""
    model = check["status"]
    base = baseline if baseline in STATUS_ORDER else "intact"
    verified = verdict == "pass"
    out = dict(check, model_status=model, audit=verdict, verified=verified)
    if not verified:
        out.update(status=base, point=None, kept=True)
    return out


def drop_alert_check(r, text: str, ctx: Context) -> dict:
    """The -20% drop alert: the latest filing (+ news if any). News alone only ever says `watch`."""
    news = ctx.news or []
    prompt = (f"Company: {ctx.company} ({ctx.ticker}). Newest grade {r.grade}.\nTHESIS:\n{ctx.previous_thesis or '(none written)'}\n"
              "NEWS:\n" + ("\n".join(f"- {n}" for n in news) or "(no news available — filing only)")
              + "\n\nFILING EXCERPTS:\n" + _excerpts(text, ["risk", "revenue", "debt", "decline", "customers", "guidance"]))

    def check(d):
        if d.get("status") not in STATUSES:
            raise ValueError("`status` must be intact, broken or watch")

    d = ask_json("strong", DROP_SYSTEM, prompt, check, ctx)
    status, quote = d["status"], (d.get("quote") or "").strip()
    min_chars = (config.settings().get("ai") or {}).get("min_quote_chars", 20)
    in_filing = bool(quote) and filing.quote_in(text, quote, min_chars)
    if status == "broken" and not in_filing:
        status = "watch"  # news (or an unverified claim) alone never breaks a thesis
    return {"status": status, "reason": (d.get("reason") or "").strip(), "quote": quote if in_filing else "",
            "news_used": bool(news)}


# --- the auditor's checks -------------------------------------------------------------------------------------------------

FIGURE_TERMS = {
    "revenue": ["total revenue", "revenue"], "operating": ["income from operations", "operating income"],
    "net": ["net income"], "op_cash": ["net cash provided by operating activities"],
    "capex": ["purchases related to property and equipment", "purchases of property"],
    "shares": ["diluted", "weighted average shares"],
}


def figure_items(r) -> list[dict]:
    last, items = r.last, []
    for fig, terms in FIGURE_TERMS.items():
        v = (r.figures.get(fig) or {}).get(last)
        if v is None:
            continue
        # the period is a short code the rule card explains: the words of a claim become the excerpts' search terms, and a
        # longer text pushed balance-sheet rows out of them
        item = {"id": fig, "claim": f"{fig} = {v.value:,.0f} ({v.tag}), period end {last} ({_period(v)}), in {r.currency}",
                "terms": terms, "values": [] if v.form == "user" else [v.value]}
        if fig == "shares":
            item["claim"] = (f"Weighted average diluted shares = {v.value:,.0f} shares, "
                             f"({v.tag}), period start {v.start or '?'}, period end {v.end} ({_period(v)})")
        if v.ttm:  # a last-4-quarters total is in no filing: its two year-to-date parts are (GE, 2026-10-06)
            item["values"] = [v.ttm["ytd"], v.ttm["ytd_previous_year"]]  # the 4-quarter total itself is printed nowhere
            item["note"] = (f"TTM = the last annual report's {v.ttm['annual']:,.0f} (in the 10-K, not in this filing) + this year to "
                            f"date {v.ttm['ytd']:,.0f} − the same period a year before {v.ttm['ytd_previous_year']:,.0f}. Check the "
                            "two year-to-date figures against this filing; never fail the total for differing from one column")
        items.append(item)
    if last in r.liquid:
        v = r.liquid[last]
        items.append({"id": "liquid", "claim": "liquid assets = " + " + ".join(f"{k} {x:,.0f}" for k, x in v.parts.items())
                      + f" = {v.value:,.0f}, period end {last} (BS)", "note": "by our rule only cash, short-term investments and marketable debt securities count; "
                      "equity securities and stakes in other companies are left out on purpose; only parts with a balance-sheet line "
                      "of their own count: a part with no line of its own (e.g. time deposits inside other current assets) is not "
                      "counted — never fail liquid assets for leaving it out; restricted cash counts when the filing reports cash "
                      "and restricted cash as one line — never fail for that", "terms": ["cash and cash equivalents", "marketable securities", "short-term investments"],
                      "values": [v.value, *v.parts.values()]})
    if last in r.debt:
        v = r.debt[last]
        items.append({"id": "debt", "claim": "debt = " + " + ".join(f"{k} {x:,.0f}" for k, x in v.parts.items())
                      + f" = {v.value:,.0f}, period end {last} (BS), in {r.currency}" + (" (assumed 0: nothing reported)" if getattr(v, "assumed", False) else ""),
                      "note": auditor.debt_rule(),
                      "terms": ["senior notes", "long-term debt", "short-term debt", "borrowings", "notes payable", "finance lease", "capital lease"],
                      "values": [] if getattr(v, "assumed", False) else [v.value, *v.parts.values()]})
    return items


def _period(v) -> str:
    """The period code of a figure (rule card 1 explains them): a 4-quarter total compared with a 6-month row is a false fail."""
    if v.form == "user":
        return "given by me"
    if v.ttm:
        return "TTM"
    if v.form in FORMS_QUARTER:
        return "Q"
    return "FY"


def reading_items(why: list[Why], thesis: dict | None = None) -> list[dict]:
    items = [{"id": w.id, "claim": w.answer, "quote": w.quote, "kind": w.kind, "what": w.what, "terms": []}
             for w in why if w.verified]
    m = (thesis or {}).get("moat")
    if m and m["status"] != "none":  # the moat's reason must be in its quote too (roadmap 10.6, B1)
        items.append({"id": "moat", "claim": f"moat {m['kind']} ({m['customer']}): {m['why']}", "quote": m["quote"],
                      "kind": "company_specific", "what": "the moat: why a rival cannot easily take the customers", "terms": []})
    return items


def audit_plan(ctx, r, previous_grade, data_check, new_thesis):
    reasons = []
    if ctx.first:
        reasons.append("first_card")
    if new_thesis:
        reasons.append("first_thesis")
    if ctx.full_audit:
        reasons.append("requested")
    if {previous_grade, r.grade} == {"solid", "weak"}:
        reasons.append("grade_change")
    kinds = {"figure", "reading"} if reasons else set()
    if data_check:
        kinds.add("figure")
        reasons.append("data_check")
    sample = (config.settings().get("ai") or {}).get("audit_sample", 5)
    if sample and ctx.rng.randrange(sample) == 0:
        kinds |= {"figure", "reading"}
        reasons.append("sampled")
    return kinds, "+".join(reasons) or ("not_sampled" if sample else "sampling_off")


def saved_thesis_claims(text):
    """Read only the numbered lists written by thesis_text. Never treat notes or the old moat as new evidence."""
    def numbered(section):
        pieces = re.split(r"^(\d+)\. ", section.strip(), flags=re.M)
        if pieces[0] or pieces[1::2] != [str(n) for n in range(1, len(pieces[1::2]) + 1)]:
            return []
        return [piece.strip() for piece in pieces[2::2]]

    _, start, lists = text.partition("Why it is owned:\n")
    reasons, middle, breaks = lists.partition("\nWhat would break it:\n")
    reasons, breaks = numbered(reasons), numbered(breaks)
    if start and middle and 1 <= len(reasons) <= 3 and len(breaks) == 3 and all(reasons + breaks):
        return {"reasons": reasons, "breaks": breaks}
    return None


def thesis_items(thesis):
    """Check factual premises separately from the proposed future thresholds."""
    if not thesis:
        return []
    return [{"id": f"{kind}:{n}", "claim": claim, "kind": kind,
             "what": "Check against the original filing. A threshold is a proposed test."}
            for key, kind in (("reasons", "thesis_reason"), ("breaks", "thesis_break"))
            for n, claim in enumerate(thesis[key], 1)]


def company_result(part, planned, r):
    """Only audits independently scheduled for the company can affect the shared verdict."""
    checks = [a for a in part.audits if a.audit in planned]
    if not planned:
        return "skipped"
    if any(a.result == "fail" for a in checks):
        return "fail"
    if any(a.error for a in checks) or not part.thesis_stage:
        return "error"
    if planned != {"figure", "reading"} or {a.audit for a in checks} != planned:
        return "partial"
    if any(a.annual_source and not a.annual_source["excerpts"] for a in checks):
        return "partial"
    if any(a.result != "pass" or not a.items for a in checks):
        return "partial"
    if len(part.why) != len(why_items(r)) or any(not w.verified for w in part.why):
        return "partial"
    if part.thesis and part.thesis["moat"]["status"] == "none":
        return "partial"
    return "pass"


def should_audit(ctx: Context, r, previous_grade: str | None, data_check: bool) -> set[str]:
    """Which cards run on this analysis (roadmap, "When agent 3's auditor runs")."""
    return audit_plan(ctx, r, previous_grade, data_check, False)[0]


def run_ai(r, text: str, ctx: Context, annual: dict | None = None) -> AIPart:
    """All of agent 3's AI parts for one analysis. Never raises for an AI problem: it notes it and carries on.
    `annual`: the last annual report ({"text", "label"}) for a first thesis whose newest filing is a quarter (the moat)."""
    part = AIPart()
    if r.out_of_scope:
        return part
    try:
        part.why = ask_why(r, text, ctx)
    except (ai.AIError, AIFormatError) as exc:
        part.notes.append(f"The 'why?' answers are missing: {exc}")
    try:
        if ctx.previous_thesis is None:
            part.thesis = first_thesis(r, part.why, text, ctx, annual)
            part.moat_reason = part.thesis["moat"].get("gap")
            if annual:
                part.annual_excerpts = len(moat_excerpts(annual))
                part.annual_filing = annual.get("filing")
        else:
            part.check = thesis_check(r, part.why, text, ctx)
            part.thesis_status = part.check["status"]
    except (ai.AIError, AIFormatError) as exc:
        part.notes.append(f"The thesis could not be written or checked: {exc}")

    previous_grade = ctx.grades[-1] if ctx.grades else None
    data_check = any(f["flag"] == "data_check" for _, f in open_flags(r))
    planned, part.audit_reason = audit_plan(ctx, r, previous_grade, data_check, bool(part.thesis))
    kinds = planned.copy()
    trig = sell.trigger(ctx.in_portfolio, r.grade, ctx.grades, part.thesis_status)
    if trig:
        part.audit_reason += "+sell"  # private, never exported
        kinds |= {"figure", "reading", "sell"}  # before a sell suggestion everything behind it is checked

    done = {}
    claims = part.thesis
    if ctx.full_audit and ctx.previous_thesis:
        claims = saved_thesis_claims(ctx.previous_thesis)
        if not claims:
            part.notes.append("Saved thesis lists could not be parsed. Evidence review incomplete.")

    def audit(kind, items):
        if kind in done or not items:
            return done.get(kind)
        extra = {}
        if kind == "reading":
            extra["figures"] = our_figures.block(r)
            if claims and annual:
                extra["annual"] = annual
        res = auditor.audit(kind, items, text, run=ctx.run, stock_id=ctx.stock_id, **extra)  # any family (my decision, 2026-10-09)
        part.audits.append(res)
        done[kind] = res
        return res

    if "figure" in kinds:
        audit("figure", figure_items(r))
    if "reading" in kinds:
        from_annual = bool(part.thesis and part.thesis["moat"].get("source"))
        items = reading_items(part.why, None if from_annual else part.thesis)
        items.extend(thesis_items(claims))
        check_item = thesis_check_item(part.check)
        if check_item:
            items.append(check_item)
        res = audit("reading", items)
        if from_annual and part.thesis["moat"]["status"] != "none":
            # the moat's quote is in the annual report: the auditor reads that text for it, in a call of its own
            res = auditor.audit("reading", reading_items([], part.thesis), annual["text"], run=ctx.run, stock_id=ctx.stock_id,
                                figures=our_figures.block(r))
            part.annual_audit = res
            part.audits.append(res)
        failed_moat = [i for i in (res.failed() if res is not None else []) if i["id"] == "moat"]
        if part.thesis and part.thesis["moat"]["status"] != "none":
            verdict = next((i["verdict"] for i in res.items if i["id"] == "moat"), None)
            part.moat_reason = ("rejected" if failed_moat else "audit_error" if res.error else
                                "unconfirmed" if verdict != "pass" else "supported" if
                                part.thesis["moat"]["status"] == "shown" else "figures_missing_support")
        if failed_moat and part.thesis:
            # the auditor says the quote does not show it: no moat, said apart from a quote that was never found; the rejected
            # quote and the auditor's reason stay on the card so I can judge them (moat quote selection, first step)
            m = part.thesis["moat"]
            m.update(status="none", rejected=True, rejected_quote=m.get("quote") or "",
                     rejected_reason=(failed_moat[0].get("reason") or "").strip(), quote="")
            if m.get("source"):
                m["rejected_source"] = m["source"]
            m.pop("source", None)
            part.notes.append("Moat: the auditor says the quote does not show it — kept as no moat shown.")
    if part.thesis and part.thesis.get("moat", {}).get("status") == "claimed":
        part.notes.append(f"Moat claimed but not seen in the figures ({part.thesis['moat']['kind']}): capital return and margins "
                          "do not show it yet.")
    if part.check:
        part.check = gate_check(part.check, check_verdict(done.get("reading")), ctx.previous_thesis_status)
        part.thesis_status = part.check["status"]
        if part.check.get("kept"):
            part.notes.append(f"Thesis check: the model said {part.check['model_status']}; its reason was not confirmed by the "
                              f"auditor ({part.check['audit']}), so the status stays {part.thesis_status}.")
        if trig == "thesis_broken" and not (part.thesis_status == "broken" and part.check["verified"]):
            # Never use a fresh, unconfirmed reason for a new thesis-based sell suggestion, even if the
            # previously audited status was already broken. Independent grade triggers remain eligible.
            trig = sell.trigger(ctx.in_portfolio, r.grade, ctx.grades, None)
    part.company_audit = company_result(part, planned, r)
    if ctx.full_audit and ctx.previous_thesis and not claims and part.company_audit == "pass":
        part.company_audit = "partial"
    part.unverified = any(_real_fails(a) for a in part.audits)

    if trig:
        evidence = _evidence(r, part, trig)
        item = {"id": "sell", "claim": f"{sell.TRIGGERS[trig]} — " + " | ".join(evidence), "terms": ["risk", "revenue", "debt"]}
        audit("sell", [item])
        held = hold_reason(done)
        text_out = sell.message(ctx.ticker, trig, evidence, data_check or any(f["flag"] == "finance_arm" for _, f in open_flags(r)),
                                   held, ctx.filing)
        part.sell = {"trigger": trig, "text": text_out, "status": "held" if held else "sent", "evidence": evidence}
    return part


def _real_fails(a) -> list[dict]:
    """The failed items that count against the entry: a failed moat item only turns the moat into "no moat shown"."""
    return [i for i in a.failed() if i.get("id") not in HANDLED_APART] if a.result == "fail" else []


def hold_reason(done: dict) -> tuple[str, str] | None:
    """Why a sell suggestion is held back, or None when every audit behind it passed (roadmap, "Changes after the phase 2 audit").
    The figure audit and the sell audit must have run and passed; the reading audit must pass when it ran."""
    for kind in ("figure", "sell"):
        if done.get(kind) is None:
            return "not_run", f"the {kind} audit did not run"
    ran = [a for a in done.values() if a is not None]
    errors = [a for a in ran if a.error]
    if errors:
        return "not_run", "; ".join(f"{a.audit}: {a.error}" for a in errors)
    failed = [a for a in ran if _real_fails(a)]
    if failed:
        return "disagrees", "; ".join(f"{a.audit}: " + ", ".join(i["id"] for i in _real_fails(a)) for a in failed)
    open_ = lambda a: [i for i in a.items if i["verdict"] != "pass" and i.get("id") not in HANDLED_APART]  # never hold a sell
    unconfirmed = [a for a in ran if a.result != "pass" and (open_(a) or not a.items)]
    if unconfirmed:
        return "unconfirmed", "; ".join(
            f"{a.audit} ({len(open_(a))} of {len(a.items)} items not confirmed)" for a in unconfirmed)
    return None


def _evidence(r, part: AIPart, trig: str) -> list[str]:
    ev = [f"grade {r.grade}; decisive measures: " + ", ".join(f"{n} {m['mark'] or 'not_computed'}" for n, m in r.measures.items() if m["decisive"])]
    if trig == "thesis_broken" and part.check:
        ev.append(f"thesis point {part.check['point']}: {part.check['reason']}" + (f' — "{part.check["quote"]}"' if part.check["quote"] else ""))
    ev += [f"{w.what}: {w.answer}" + (f' — "{w.quote}"' if w.quote else "") for w in part.why if w.verified][:3]
    return ev
