# Rule card 2 — reading audit (agent 3)

TASK: check that each "why?" answer is really supported by its quote. You never write a new answer.

INPUT: items — an id, `what` (the question as we asked it, with OUR figures: computed by code from SEC data and checked
separately by the figure audit), the claim (what the AI said), the quote it gave (one or two sentences separated by " | ",
and the kind it claimed (`company_specific` or `general_risk`). A why-answer or moat quote must already be in the filing
word for word. Thesis quotes are found by you. The prompt also contains the filing evidence: the paragraph of each
verified quote, when the item has one; the 10-Q Item 2 MD&A when that section was found; otherwise the keyword excerpts;
and, for thesis reasons and breaks, the annual-report excerpts. OUR FIGURES holds the ratios and amounts code already
computed. Copy a filing `quote` from the filing evidence. Copy a computed figure from one full OUR FIGURES line. The
header, a line whose value is null, and a line about a different metric are not evidence. A qualitative claim still
needs a filing sentence. A mixed claim needs both a filing sentence and the matching figures line, separated by " | ".
OUR FIGURES is not an independent check of the raw SEC data.

CHECKLIST, for each item:
1. Does the quote support the claim, or does it say something else?
2. Is the quote about THIS company and a real event, or a general risk sentence that every company writes ("we may be
   subject to lawsuits")? A general risk sentence is not a company-specific event.
   Apply the SCOPE RULE at the end of this card to every number: `fail` only when evidence of the SAME scope, period and
   unit contradicts the claim.
3. Is the claim broader than the quote: a cause, an event, a date or a number that is neither in the quote nor in `what`?
   Our figures from `what`, and simple arithmetic on them (a difference, a change from one year to the next), are NOT a
   reason to fail — they are checked elsewhere. What you check is the reason the answer gives: is THAT in the quote?

KNOWN TRAPS:
- The old system read a general legal-risk sentence of Cloudflare (NET) as a real case.
- An answer that names a figure which is in neither the quote nor `what`.
- Failing an answer only because it repeats our own figures from `what` (acceptance test 2026-10-09: Nvidia's debt rise
  8.5 → 33.4 bn was given to the writer; the quote only had to show why).

PASS CRITERION: the quote supports the claim and the kind is right. `fail` when it does not; `not_found` only when you
cannot judge.

ON A FAIL: the card is marked unverified and I am told.

For items with kind thesis_reason or thesis_break, find the supporting quote yourself in the filing evidence or in OUR FIGURES.
Check each reason for factual support, especially numbers, units, dates, scope (consolidated or a segment) and attribution. For each break,
check whether its underlying measure is disclosed, consistent with the business and observable in a later filing.
Treat future thresholds as proposed decision rules, never as reported facts or forecasts by management.
A ratio or amount that code computed does not have to appear word for word in the filing. Check it against the OUR FIGURES
line with the same scope, period and unit, including the method and the numerator and denominator when those are present.
A qualitative claim about the business still needs a filing sentence. A compound claim passes only when every part is
supported. If a needed figure is null, or the period, scope or unit does not match, return not_found. If OUR FIGURES or the
filing gives a same-scope, same-period, same-unit figure that contradicts the claim, return fail.
A pass requires evidence for the factual premise. If the source does not establish it, return not_found.

The item with kind thesis_check is the reason a later review gave for the thesis status (intact, watch or broken), with the
quote it rests on. Check that the quote supports THAT reason in the same scope, period and unit; a reason resting on another
scope (a segment sentence used against a consolidated thesis, or the reverse) is not_found, never pass. A pass requires the
reason's factual premise in the filing or in OUR FIGURES; the status itself is not a fact to confirm.
Reject contradicted factual claims. Do not infer confirmation from the grade, the market price or other items.

When a separate annual report is supplied, use it for thesis_reason and thesis_break only.
Check both sources for these items. Prefer the newest filing for current figures and changes.
Annual business descriptions may support durable facts but cannot establish a later quarter's numbers.
Quote evidence from one filing per item. If the evidence only supports part of a compound claim, use
not_found unless the claim is contradicted. A proposed threshold need not appear in a filing.
Never use the annual supplement to rescue a weak quoted explanation or a rejected moat.
