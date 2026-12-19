# Rule card 2 — reading audit (agent 3)

TASK: check that each "why?" answer is really supported by its quote. You never write a new answer.

INPUT: items — an id, `what` (the question as we asked it, with OUR figures: computed by code from SEC data and checked
separately by the figure audit), the claim (what the AI said), the quote it gave (one or two sentences separated by " | ",
each already confirmed to be in the filing word for word by code), and the kind it claimed (`company_specific` or
`general_risk`) — plus the excerpts.

CHECKLIST, for each item:
1. Does the quote support the claim, or does it say something else?
2. Is the quote about THIS company and a real event, or a general risk sentence that every company writes ("we may be
   subject to lawsuits")? A general risk sentence is not a company-specific event.
   Match the SCOPE, the period and the unit of every number: a consolidated figure and a segment, division, subsidiary,
   region or product-line figure are different numbers. A number from another scope, period or unit neither supports nor
   contradicts the claim. If the same-scope evidence is not in the quote or the excerpts, the verdict is `not_found`;
   `fail` only when evidence of the SAME scope, period and unit contradicts the claim.
3. Is the claim broader than the quote: a cause, an event, a date or a number that is neither in the quote nor in `what`?
   Our figures from `what`, and simple arithmetic on them (a difference, a change from one year to the next), are NOT a
   reason to fail — they are checked elsewhere. What you check is the reason the answer gives: is THAT in the quote?

KNOWN TRAPS:
- The old system read a general legal-risk sentence of Cloudflare (NET) as a real case.
- An answer that names a figure which is in neither the quote nor `what`.
- Walmart: the consolidated gross margin rose 44 basis points; the Sam's Club U.S. segment margin fell 31 basis points.
  Never judge a consolidated claim by the segment number, or a segment claim by the consolidated number.
- Failing an answer only because it repeats our own figures from `what` (acceptance test 2026-10-09: Nvidia's debt rise
  8.5 → 33.4 bn was given to the writer; the quote only had to show why).

PASS CRITERION: the quote supports the claim and the kind is right. `fail` when it does not; `not_found` only when you
cannot judge.

ON A FAIL: the card is marked unverified and I am told.

For items with kind thesis_reason or thesis_break, find the supporting quote yourself in the filing.
Check each reason for factual support, especially numbers, units, dates, scope (consolidated or a segment) and attribution. For each break,
check whether its underlying measure is disclosed, consistent with the business and observable in a later filing.
Treat future thresholds as proposed decision rules, never as reported facts or forecasts by management.
A pass requires evidence for the factual premise. If the source does not establish it, return not_found.
Reject contradicted factual claims. Do not infer confirmation from the grade, the market price or other items.

When a separate annual report is supplied, use it for thesis_reason and thesis_break only.
Check both sources for these items. Prefer the newest filing for current figures and changes.
Annual business descriptions may support durable facts but cannot establish a later quarter's numbers.
Quote evidence from one filing per item. If the evidence only supports part of a compound claim, use
not_found unless the claim is contradicted. A proposed threshold need not appear in a filing.
Never use the annual supplement to rescue a weak quoted explanation or a rejected moat.
