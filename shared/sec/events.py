"""Is a Yahoo "split" event a real split? (Yahoo audit F-04.)

Yahoo lists some distributions of other companies' shares (spin-offs) as split events with an arbitrary ratio (GE 1.281, 1.253).
A real split changes the share count the company itself reports; a distribution does not. So an event is judged by the
issuer's own share counts: the same period as reported in a filing before the event and in a filing after it (a restatement),
else the nearest periods on either side. No ticker is named here.

    classify_event(series, day, ratio) -> "split" | "distribution" | "unverified"

`series`: one list per share-count tag, each row (period, filed, value) — `period` is the period end (a string).
"""
from __future__ import annotations

from math import isfinite

SMALL = 0.06      # an event within 6 % of 1 is a small adjustment, never a split (same limit as `share_factor`)
TOLERANCE = 0.12  # the observed change may differ from the ratio by 12 %: buybacks, rounding, a mixed restatement


def observed_change(rows, day: str) -> tuple[float | None, str]:
    """The share-count change across `day` from one tag's rows, and which evidence gave it."""
    rows = [r for r in rows if r[2] and isfinite(r[2]) and r[2] > 0]
    pairs = []
    for period in {r[0] for r in rows}:
        before = [r for r in rows if r[0] == period and r[1] < day]
        after = [r for r in rows if r[0] == period and r[1] > day]
        if before and after:
            pairs.append((period, max(before, key=lambda r: r[1])[2], min(after, key=lambda r: r[1])[2]))
    if pairs:
        period, old, new = max(pairs)
        return new / old, f"same period {period} restated"
    before = [r for r in rows if r[1] < day]
    after = [r for r in rows if r[1] > day]
    if before and after:
        old = max(before, key=lambda r: (r[0], r[1]))
        new = min((r for r in after if r[0] > old[0]), key=lambda r: (r[0], r[1]), default=None)
        if new:
            return new[2] / old[2], f"adjacent periods {old[0]} → {new[0]}"
    return None, "no share count on both sides of the event"


def classify_event(series: list[list], day: str, ratio) -> str:
    if ratio is None or not isfinite(ratio) or ratio <= 0:
        return "unverified"
    if abs(ratio - 1) < SMALL:
        return "distribution"
    for rows in series:
        obs, _ = observed_change(rows, day)
        if obs is None:
            continue
        as_split, as_distribution = abs(obs / ratio - 1), abs(obs - 1)
        if min(as_split, as_distribution) >= TOLERANCE:
            return "unverified"
        return "split" if as_split < as_distribution else "distribution"
    return "unverified"
