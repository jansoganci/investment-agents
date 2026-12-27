"""What the Eye's passes did, from the database. Reads only: no write, no network, no model.

    python -m agents.eye.report today     the passes of today (Istanbul), source by source, and what is still open
    python -m agents.eye.report week      the same for today and the 6 days before
    python -m agents.eye.report errors    only what went wrong in those 7 days, and what is still open

Rules: what was not recorded is "unknown", never 0 and never guessed. Addresses are shown without their query part. A scan from
before the records began does not exist here."""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timedelta

from agents.eye import recovery, scanlog
from agents.eye.sites import SITES
from shared import clock, config, runlog
from shared import db as dbmod

USAGE = "usage: python -m agents.eye.report today|week|errors"
TRACKING_VERSION = 20
RECOVERY_VERSION = 21
SHOWN = 20                      # addresses listed per heading; the rest are counted

REASONS = {
    "cap": "the page limit of one pass was reached",
    "guard": "too many new addresses (guard); none was read",
    "no_cookie": "no login cookie",
    "blocked": "the site blocked us",
    "fail_streak": "three pages in a row failed",
    "other_source_stopped": "the other source stopped the pass",
    "fetch_error": "the network failed",
    "not_a_sitemap": "the sitemap could not be read",
    "http_error": "the site answered with an error",
    "parse_error": "the page could not be parsed",
    "body_not_found": "the post body was not found",
    "item_failures": "some pages failed",
    "internal_error": "the program failed",
    "interrupted": "the program was interrupted",
    "accept_many": "skipped by --accept-many",
    "pass_stopped": "the pass stopped before this stage",
    "model_unavailable": "no model was available",
    "all_models_cut": "every model cut its answer",
    "unusable_answer": "the answer could not be used",
    "not_answered": "the model left this name out",
    "sec_unavailable": "SEC could not be asked",
    "write_error": "the file could not be written",
    "no_full_text": "no full text",
    "no_summary": "no summary",
    "stage_disabled": "the step is switched off",
    "nothing_sent": "the AI client refused before asking (the monthly limit)",
    "still_cut": "the page is still cut",
    "still_empty": "the body is still empty",
    "interrupted_retry": "the retry was interrupted",
}


def why(code: str | None) -> str:
    return REASONS.get(code, code or "unknown reason")


def site_name(key: str) -> str:
    return SITES[key].name if key in SITES else key


def rows(conn, sql: str, args=()) -> list[dict]:
    cursor = conn.execute(sql, args)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def when(stamp: str) -> datetime:
    return clock.local(clock.parse_utc(stamp))


def alive_runs(conn, now: datetime) -> set[int]:
    """Runs that may still be working: marked running, and younger than the age at which a run is called abandoned."""
    limit = clock.utc_iso(now - runlog.ABANDONED_AFTER)
    return {r[0] for r in conn.execute("SELECT id FROM runs WHERE status = 'running' AND started_at >= ?", (limit,))}


def shown(lines: list[str]) -> list[str]:
    return lines[:SHOWN] + ([f"  … and {len(lines) - SHOWN} more"] if len(lines) > SHOWN else [])


# --- passes ---------------------------------------------------------------------------------------------------------------

def scans_between(conn, first_day: str, last_day: str) -> list[dict]:
    """Every scan whose day (the declared slot's day when known, else the day it was recorded) is in the period."""
    out = []
    for scan in rows(conn, "SELECT * FROM eye_scans ORDER BY id"):
        scan["day"] = scan["intended_date"] or clock.today_local(clock.parse_utc(scan["created_at"]))
        if first_day <= scan["day"] <= last_day:
            out.append(scan)
    return out


def passes(scans: list[dict]) -> list[list[dict]]:
    grouped: dict = {}
    for scan in scans:
        # without a `runs` row (never in a job), the sources of one pass still share the moment they were registered
        grouped.setdefault(scan["run_id"] if scan["run_id"] is not None else ("no run", scan["created_at"]), []).append(scan)
    return list(grouped.values())


def state_of(scan: dict, alive: set[int]) -> str:
    """complete | partial | failed | not_attempted | in_progress | interrupted"""
    open_scan = scan["outcome"] == "running" or (scan["outcome"] == "not_attempted" and scan["reason"] is None)
    if not open_scan:
        return scan["outcome"]
    return "in_progress" if scan["run_id"] in alive else "interrupted"


def source_line(conn, scan: dict, state: str) -> str:
    name = site_name(scan["site"])
    if state == "not_attempted":
        return f"{name}: NOT ACCESSED — {why(scan['reason'])}"
    http = f", HTTP {scan['http_status']}" if scan["http_status"] not in (None, 200) else ""
    if scan["candidates"] is None:
        text = {"failed": f"FAILED — {why(scan['reason'])}{http}", "in_progress": "in progress",
                "interrupted": "INTERRUPTED before its sitemap was read"}.get(state, state)
        return f"{name}: {text}; number of new posts unknown"
    if scan["reason"] == "baseline":
        return f"{name}: first run — {scan['baseline_count']} addresses recorded as seen, nothing read"
    done = Counter(dict(conn.execute("SELECT result, count(*) FROM eye_items WHERE scan_id = ? GROUP BY result", (scan["id"],)).fetchall()))
    pending = scan["candidates"] - sum(done.values())
    head = {"complete": "complete", "partial": f"PARTIAL — {why(scan['reason'])}", "failed": f"FAILED — {why(scan['reason'])}",
            "in_progress": "in progress", "interrupted": "INTERRUPTED — no finish was recorded"}[state]
    parts = [f"listed {scan['sitemap_total']} ({scan['sitemap_unique']} different)", f"seen before {scan['already_seen']}",
             f"new {scan['candidates']}"]
    results = ", ".join(f"{label} {done[key]}" for key, label in (
        ("read", "read"), ("text_missing", "cut by paywall"), ("empty", "empty body"), ("glossary", "glossary"), ("gone", "gone"),
        ("failed", "failed"), ("skipped", "skipped")) if done[key])
    if results:
        parts.append(results)
    if pending:
        because = scan["reason"] if state == "partial" else None
        parts.append(f"not processed {pending} ({why(because) if because and because != 'item_failures' else 'reason unknown'})")
    line = f"{name}: {head}; " + "; ".join(parts)
    if scan["sitemap_unique"] != scan["already_seen"] + scan["candidates"]:
        line += "  [COUNTS DO NOT ADD UP]"
    return line


def pass_lines(conn, group: list[dict], alive: set[int]) -> list[str]:
    first = group[0]
    states = [state_of(s, alive) for s in group]
    start = when(first["created_at"])
    finished = [s["finished_at"] for s in group]
    if "in_progress" in states:
        end = "still running"
    elif "interrupted" in states or not any(finished):
        end = "finish time unknown"
    else:
        end = f"finished {when(max(f for f in finished if f)):%H:%M}"
    if first["triggered_by"] == "scheduled" and first["intended_slot"]:
        label = f"scheduled for {first['intended_slot']}" + ("" if first["intended_date"] else " (day of the slot unknown)")
    elif first["triggered_by"] == "scheduled":
        label = "scheduled, slot unknown"
    else:
        label = "not labelled as scheduled"
    extra = " --accept-many" if first["accept_many"] else ""
    head = f"  Pass started {start:%Y-%m-%d %H:%M}, {end} · {label}{extra}"
    return [head] + [f"    {source_line(conn, s, state)}" for s, state in zip(group, states)]


def unattributed(conn) -> list[tuple[datetime, str | None]]:
    """(start, declared slot) of every pass that cannot be tied to a slot of a known day: not labelled scheduled, or slot or day unknown."""
    return [(when(stamp), slot) for stamp, slot in conn.execute(
        "SELECT DISTINCT created_at, intended_slot FROM eye_scans WHERE triggered_by != 'scheduled' OR intended_date IS NULL")]


def coverage(day: str, day_passes: list[list[dict]], now: datetime, tracked_since: datetime, loose: list) -> dict:
    """Which of the day's slots have a pass on record. Only a pass that says it was scheduled for that slot of that day confirms it.
    A slot without one is "unknown" when some other pass might have been it, and "missing" only when none could."""
    recorded = [g[0]["configured_slots"] for g in day_passes if g[0]["configured_slots"]]
    current = (config.settings().get("hours") or {}).get("eye") or []
    slots = recorded[-1].split(",") if recorded else list(current)
    local_now = clock.local(now)

    def moment(slot: str) -> datetime:
        hour, minute = (int(part) for part in slot.split(":"))
        return datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=clock.LOCAL)

    def matches(group: list[dict]) -> bool:
        first = group[0]
        return first["triggered_by"] == "scheduled" and first["intended_date"] == day and first["intended_slot"] in slots

    def might_have_been(slot: str) -> bool:
        start = moment(slot)
        return any((declared is None and -scanlog.EARLY <= at - start < scanlog.LATE)        # e.g. after midnight, unlabelled
                   or (declared == slot and timedelta(0) <= at - start < timedelta(days=1))   # its slot said, its day not
                   for at, declared in loose)

    confirmed = {g[0]["intended_slot"] for g in day_passes if matches(g)}
    due = [s for s in slots if s in confirmed or tracked_since <= moment(s) <= local_now]
    unlabelled = sum(g[0]["triggered_by"] != "scheduled" for g in day_passes)
    unmatched = sum(g[0]["triggered_by"] == "scheduled" and not matches(g) for g in day_passes)
    open_slots = [s for s in due if s not in confirmed]
    unknown = [s for s in open_slots if unlabelled or unmatched or might_have_been(s)]
    return {"slots": slots, "from_settings": not recorded, "due": due, "confirmed": [s for s in due if s in confirmed],
            "unlabelled": unlabelled, "unmatched": unmatched, "unknown": unknown, "missing": [s for s in open_slots if s not in unknown]}


def coverage_lines(c: dict) -> list[str]:
    if not c["slots"]:
        return ["  No schedule is configured."]
    note = " (today's settings; nothing was recorded that day)" if c["from_settings"] else ""
    if c["due"]:
        which = f" ({', '.join(c['confirmed'])})" if c["confirmed"] else ""
        out = [f"  Confirmed scheduled passes: {len(c['confirmed'])} of {len(c['due'])} due slots{which}{note}."]
    else:
        out = [f"  Confirmed scheduled passes: none of the {len(c['slots'])} slots was due yet since records began{note}."]
    out.append(f"  Unlabelled passes: {c['unlabelled']}" + (" (not counted as scheduled coverage)." if c["unlabelled"] else "."))
    if c["unmatched"]:
        out.append(f"  Scheduled passes that cannot be matched to a slot of this day: {c['unmatched']}.")
    if c["unknown"]:
        out.append(f"  Unknown coverage: {', '.join(c['unknown'])}.")
    if c["missing"]:
        out.append(f"  No pass recorded for: {', '.join(c['missing'])}.")
    if c["due"] and not c["unknown"] and not c["missing"]:
        out.append("  Unknown coverage: none.")
    return out


# --- what became of an address --------------------------------------------------------------------------------------------
#
# The one rule, for the day's counts, the open list and the errors view alike:
#   collected    the page was read with its text ('read'). The only success.
#   closed       'gone', 'glossary' or 'skipped': no text was collected and it is not tried again.
#   outstanding  everything else: never tried, 'failed', 'text_missing', 'empty'. A later attempt that ends in one of
#                these resolves nothing.

COLLECTED = "read"
CLOSED = ("gone", "glossary", "skipped")


def disposition(results: list[str]) -> str | None:
    """The state of an address after these attempts, oldest first: once collected it stays collected; else the answer that
    closed it; else the last attempt's. None = never tried."""
    if COLLECTED in results:
        return COLLECTED
    closing = [r for r in results if r in CLOSED]
    if closing:
        return closing[-1]
    return results[-1] if results else None


def history(conn) -> dict[int, list[str]]:
    """eye_urls id → every result it ever had, oldest first: those of the scans, then what a recovery found later. A day's own
    counts use only its scans' attempts, so a recovery never changes what a day showed."""
    out: dict[int, list[str]] = {}
    for url_id, result in conn.execute("SELECT url_id, result FROM eye_items ORDER BY id"):
        out.setdefault(url_id, []).append(result)
    if dbmod.version(conn) >= RECOVERY_VERSION:
        for url_id, status, reason in conn.execute(
                "SELECT i.url_id, r.status, r.reason FROM eye_recovery r JOIN eye_items i ON i.article_id = r.article_id"
                " WHERE r.stage = 'text' AND r.status IN ('succeeded', 'closed') ORDER BY r.id"):
            out[url_id].append(COLLECTED if status == "succeeded" else reason)
    return out


# --- the day's new addresses, each once -----------------------------------------------------------------------------------

OUTSTANDING = (("failed", "failed"), ("never_tried", "never tried"), ("text_missing", "cut"), ("empty", "empty"))
FINAL = (("gone", "gone"), ("glossary", "glossary"), ("skipped", "skipped"))


def seen_keys(conn) -> set[tuple[str, str]]:
    return {(site, scanlog.url_key(url)) for url, site in conn.execute("SELECT url, site FROM eye_seen")}


def reconcile(conn, scans: list[dict], seen: set) -> dict[str, dict]:
    """source → the day's new addresses, from the exact set each of the day's scans saw. An address counts once however many scans
    saw it; its state is `disposition` of the attempts of those scans, and what happened afterwards is counted apart. Scans, not
    clock times, decide the day."""
    out, past = {}, history(conn)
    for site in dict.fromkeys(s["site"] for s in scans):
        mine = [s for s in scans if s["site"] == site]
        read = [s for s in mine if s["candidate_set_id"] is not None]
        distinct: set[int] = set()
        tried: dict[int, list[tuple[int, str]]] = {}
        found = {"scans": len(mine), "unread_scans": len(mine) - len(read), "occurrences": 0, "attempts": 0, "collected": 0,
                 "outstanding": Counter(), "final": Counter(), "later_collected": 0, "later_closed": Counter(), "unrecorded": 0,
                 "outside_set": 0, "count_mismatch": 0}
        for scan in read:
            members = set(scanlog.members(conn, scan["id"]))
            found["occurrences"] += len(members)
            found["count_mismatch"] += len(members) != scan["candidates"]
            distinct |= members
            for item_id, url_id, result in conn.execute("SELECT id, url_id, result FROM eye_items WHERE scan_id = ? ORDER BY id",
                                                        (scan["id"],)):
                if url_id not in members:
                    found["outside_set"] += 1
                    continue
                found["attempts"] += result != "skipped"
                tried.setdefault(url_id, []).append((item_id, result))
        for url_id in distinct:
            then = disposition([result for _, result in sorted(tried.get(url_id, []))])      # at the end of this day
            now = disposition(past.get(url_id, []))
            if then == COLLECTED:
                found["collected"] += 1
            elif then in CLOSED:
                found["final"][then] += 1
            else:
                if then in (None, "failed") and now in (None, "failed"):
                    key = conn.execute("SELECT url_key FROM eye_urls WHERE id = ?", (url_id,)).fetchone()[0]
                    if (site, key) in seen:                 # marked seen, and no record says how
                        found["unrecorded"] += 1
                        continue
                found["outstanding"][then or "never_tried"] += 1
                if now == COLLECTED:
                    found["later_collected"] += 1
                elif now in CLOSED:
                    found["later_closed"][now] += 1
        found["resolved_later"] = found["later_collected"] + sum(found["later_closed"].values())
        found["distinct"] = len(distinct)
        found["unexplained"] = (found["distinct"] - found["collected"] - sum(found["outstanding"].values()) - sum(found["final"].values())
                                + found["outside_set"] + found["count_mismatch"])
        out[site] = found
    return out


def _breakdown(found: Counter, labels) -> str:
    text = ", ".join(f"{label} {found[key]}" for key, label in labels if found[key])
    return f" ({text})" if text else ""


def _reconciled(name: str, f: dict) -> list[str]:
    scans = f"{f['scans'] - f['unread_scans']} scan(s)"
    out = [f"    {name}: {f['distinct']} distinct · seen as new {f['occurrences']} time(s) in {scans} · {f['attempts']} attempt(s)",
           f"      collected {f['collected']} · outstanding {sum(f['outstanding'].values())}{_breakdown(f['outstanding'], OUTSTANDING)}"
           f" · other final {sum(f['final'].values())}{_breakdown(f['final'], FINAL)} · unexplained {f['unexplained']}"]
    if f["resolved_later"]:
        out.append(f"      Since then: {f['later_collected']} collected, {sum(f['later_closed'].values())} closed without collection"
                   f"{_breakdown(f['later_closed'], FINAL)}, {sum(f['outstanding'].values()) - f['resolved_later']} still outstanding.")
    if f["unexplained"]:
        out.append(f"      Unexplained: {f['unrecorded']} marked seen with no record of how, {f['outside_set']} processed outside its"
                   f" scan's set, {f['count_mismatch']} scan count(s) that disagree.")
    if f["unread_scans"]:
        out.append(f"      {f['unread_scans']} scan(s) never read the sitemap, so there may be more.")
    return out


def reconciliation_lines(found: dict[str, dict]) -> list[str]:
    if not found:
        return []
    out = ["  New addresses of the day, each counted once:"]
    known = {}
    for site, f in found.items():
        if f["scans"] == f["unread_scans"]:
            out.append(f"    {site_name(site)}: unknown — no scan read its sitemap.")
        else:
            known[site] = f
            out += _reconciled(site_name(site), f)
    if len(found) > 1 and known:
        total = {key: sum((f[key] for f in known.values()), Counter() if key in ("outstanding", "final", "later_closed") else 0)
                 for key in next(iter(known.values()))}
        partial = len(known) < len(found) or any(f["unread_scans"] for f in found.values())
        total["scans"], total["unread_scans"] = total["scans"] - total["unread_scans"], 0
        out += _reconciled("All sources" + (" (incomplete)" if partial else ""), total)
    return out


def pass_section(conn, first_day: str, last_day: str, now: datetime) -> list[str]:
    first_record = conn.execute("SELECT min(created_at) FROM eye_scans").fetchone()[0]
    if first_record is None:
        return ["No pass has been recorded yet."]
    tracked_since = when(first_record).replace(second=0, microsecond=0)
    scans = scans_between(conn, first_day, last_day)
    by_day: dict[str, list] = {}
    for group in passes(scans):
        by_day.setdefault(group[0]["day"], []).append(group)
    alive, loose, seen = alive_runs(conn, now), unattributed(conn), seen_keys(conn)
    out = [f"Records begin {tracked_since:%Y-%m-%d %H:%M}; nothing before that is known."]
    # a first pass after midnight can belong to the slot of the day before the records begin
    begins = min([f"{tracked_since:%Y-%m-%d}", *by_day])
    day = datetime.fromisoformat(max(first_day, begins)).date()
    while day.isoformat() <= last_day:
        key = day.isoformat()
        out.append(f"\n{key}")
        out += coverage_lines(coverage(key, by_day.get(key, []), now, tracked_since, loose))
        out += reconciliation_lines(reconcile(conn, [s for s in scans if s["day"] == key], seen))
        for group in by_day.get(key, []):
            out += pass_lines(conn, group, alive)
        day += timedelta(days=1)
    disabled = (config.settings().get("eye") or {}).get("skip_sites") or []
    if disabled:
        out.append(f"\nSwitched off in settings now: {', '.join(site_name(k) for k in disabled)}.")
    return out


# --- addresses still open -------------------------------------------------------------------------------------------------

def address_states(conn) -> list[dict]:
    """Every registered address with its latest result (None = seen as new, never processed)."""
    return rows(conn,
                "SELECT u.id, u.site, u.url_key, u.safe_url, u.first_seen_at, i.result, i.reason, i.recorded_at, i.article_id,"
                " (SELECT count(*) FROM eye_items x WHERE x.url_id = u.id AND x.result = 'failed') AS failures"
                " FROM eye_urls u LEFT JOIN eye_items i ON i.id = (SELECT max(id) FROM eye_items WHERE url_id = u.id) ORDER BY u.id DESC")


def listed_now(conn) -> dict[str, set[int]]:
    """site → the addresses that were still new (listed and not yet seen) at its latest sitemap reading."""
    out = {}
    for site, scan_id in conn.execute("SELECT site, max(id) FROM eye_scans WHERE candidate_set_id IS NOT NULL GROUP BY site").fetchall():
        out[site] = set(scanlog.members(conn, scan_id))
    return out


def open_addresses(conn) -> tuple[list[dict], list[dict], int]:
    """What is outstanding now, by the same rule as the day's counts: (not collected, stored without text, marked seen with no
    record of how)."""
    past = history(conn)
    addresses = address_states(conn)
    for address in addresses:
        address["result"] = disposition(past.get(address["id"], []))
    waiting = [a for a in addresses if a["result"] in (None, "failed")]
    # marked seen with no record of how: a run that does not record (the program before this one) collected it
    seen = seen_keys(conn) if waiting else set()
    unrecorded = sum((a["site"], a["url_key"]) in seen for a in waiting)
    waiting = [a for a in waiting if (a["site"], a["url_key"]) not in seen]
    incomplete = [a for a in addresses if a["result"] in ("text_missing", "empty")]
    return waiting, incomplete, unrecorded


def open_section(conn) -> list[str]:
    waiting, incomplete, unrecorded = open_addresses(conn)
    listed = listed_now(conn)
    out = ["\nOpen now (all recorded passes):"]
    if not waiting and not incomplete:
        out.append("  No address is waiting and no stored article is missing its text.")
    if unrecorded:
        out.append(f"  {unrecorded} address(es) were marked as seen later without a record of how; their outcome is unknown.")
    if waiting:
        lost = [a for a in waiting if a["id"] not in listed.get(a["site"], set())]
        failed = sum(a["result"] == "failed" for a in waiting)
        out.append(f"  Not collected yet: {len(waiting)} ({failed} failed, {len(waiting) - failed} never tried)."
                   + (f" {len(lost)} of them are no longer in the sitemap at its last reading; they are read only if it lists them again."
                      if lost else ""))
        out += shown([f"  - {a['safe_url']} — " + (f"failed {a['failures']}×, last: {why(a['reason'])}" if a["result"] else "never tried")
                      + f", new since {when(a['first_seen_at']):%Y-%m-%d %H:%M}"
                      + (" [no longer listed]" if a in lost else "") for a in waiting])
    if incomplete:
        counts = Counter(a["result"] for a in incomplete)
        out.append(f"  Stored without their text: {counts['text_missing']} cut by the paywall, {counts['empty']} empty body.")
        retry = retry_notes(conn)
        out += shown([f"  - {a['safe_url']} — {'cut' if a['result'] == 'text_missing' else 'empty'}, article #{a['article_id']}"
                      + retry.get(a["article_id"], "") for a in incomplete])
    before = conn.execute("SELECT count(*) FROM articles a WHERE a.text_missing = 1 AND NOT EXISTS"
                          " (SELECT 1 FROM eye_items i WHERE i.article_id = a.id)").fetchone()[0]
    if before:
        out.append(f"  Also {before} cut article(s) from before tracking.")
    return out


def retry_notes(conn) -> dict[int, str]:
    """article id → where the retries of a cut or empty article stand."""
    if dbmod.version(conn) < RECOVERY_VERSION:
        return {}
    limit = recovery.Limits().max_attempts
    out = {}
    for article in recovery.incomplete(conn):
        rows_ = recovery.rows_of(conn, "text", article["id"])
        tries = recovery.used(rows_)
        if any(r[1] == "exhausted" for r in rows_):
            note = f"gave up after {tries} retries"
        elif limit <= 0:
            note = "retrying is switched off"
        else:
            note = f"{tries} of {limit} retries used" + ("; waits for the site to give a full page"
                                                         if recovery.waits_for_access(conn, article) else "")
        out[article["id"]] = f" · {note}"
    return out


# --- recovery -------------------------------------------------------------------------------------------------------------

KINDS = (("text", "Cut or empty articles"), ("summary", "Summaries"), ("companies", "Company extraction"),
         ("inbox", "Inbox delivery"), ("tags", "Tag classification"))
OUTCOMES = (("succeeded", "recovered"), ("failed", "failed"), ("closed", "closed without text"),
            ("not_sent", "not sent (monthly limit)"))


def resolved(conn, stage: str, key, states: dict) -> bool:
    """Whether something that ran out of retries has been completed since (a command run by hand can do that)."""
    if stage == "text":
        return not any(a["id"] == key for a in recovery.incomplete(conn))
    if stage == "tags":
        return conn.execute("SELECT 1 FROM tags WHERE tag = ?", (key,)).fetchone() is not None
    row = states.get((stage, key))
    if row is not None and row["status"] in ("succeeded", "succeeded_empty"):
        return True
    column = {"summary": "sentence", "companies": "companies"}.get(stage)
    return column is not None and conn.execute(f"SELECT {column} FROM articles WHERE id = ?", (key,)).fetchone()[0] not in (None, "", "[]")


def recovery_section(conn, first_day: str, last_day: str, now: datetime) -> list[str]:
    if dbmod.version(conn) < RECOVERY_VERSION:
        return []
    recorded = rows(conn, "SELECT stage, article_id, tag, status, reason, created_at FROM eye_recovery ORDER BY id")
    found: dict[str, Counter] = {}
    for r in recorded:
        if r["status"] not in ("started", "exhausted") and first_day <= clock.today_local(clock.parse_utc(r["created_at"])) <= last_day:
            found.setdefault(r["stage"], Counter())[r["status"]] += 1
    out = ["\nRetries in this period:" if found else "\nRetries in this period: none recorded."]
    for stage, title in KINDS:
        if stage in found:
            out.append(f"  {title}: " + ", ".join(f"{label} {found[stage][key]}" for key, label in OUTCOMES if found[stage][key]))
    states = latest_states(conn, alive_runs(conn, now))
    gave_up = []
    for r in recorded:
        key = r["tag"] if r["article_id"] is None else r["article_id"]
        if r["status"] == "exhausted" and not resolved(conn, r["stage"], key, states):
            what = f"tag '{key}'" if r["article_id"] is None else f"article #{key}"
            reason = "interrupted_retry" if r["reason"] == "interrupted" else r["reason"]
            gave_up.append(f"  - {r['stage']}: {what} — {why(reason)}")
    if gave_up:
        out.append(f"Given up on, any age ({len(gave_up)}); not tried again:")
        out += shown(list(reversed(gave_up)))
    return out


# --- processing -----------------------------------------------------------------------------------------------------------

STAGES = (("summary", "Summaries"), ("companies", "Company extraction"), ("inbox", "Inbox delivery"), ("tags", "Tag classification"))
LABELS = (("succeeded", "succeeded"), ("succeeded_empty", "succeeded, nothing found"), ("pending", "pending"),
          ("in_progress", "in progress"), ("failed", "failed"), ("not_attempted", "not attempted"), ("unknown", "unknown"))


def latest_states(conn, alive: set[int]) -> dict:
    """(stage, article id or tag) → its newest row, corrected by what the saved data proves."""
    out = {}
    for row in rows(conn, "SELECT stage, article_id, tag, status, reason, will_retry, run_id, created_at FROM eye_processing"
                          " WHERE article_id IS NOT NULL OR tag IS NOT NULL ORDER BY id"):
        out[(row["stage"], row["article_id"] if row["tag"] is None else row["tag"])] = row
    for row in out.values():
        if row["status"] == "started":
            row["status"] = "in_progress" if row["run_id"] in alive else "unknown"
    return out


def article_state(states: dict, stage: str, article: dict) -> str:
    row = states.get((stage, article["id"]))
    saved = {"summary": article["sentence"], "companies": article["companies"]}.get(stage)
    if row is not None:
        # something else filled the column since (an older version of the program): the saved value is the proof
        if row["status"] in ("pending", "unknown") and saved not in (None, "", "[]"):
            return "succeeded"
        return row["status"]
    if stage == "summary":                                  # no record: only what the article itself proves
        return "unknown" if saved is None else ("succeeded" if saved else "failed")
    if stage == "companies":
        return "succeeded" if saved and json.loads(saved) else "unknown"
    return "unknown"


def counts_line(title: str, found: Counter) -> str:
    text = ", ".join(f"{label} {found[key]}" for key, label in LABELS if found[key])
    return f"  {title}: {text or 'nothing recorded'}"


def processing_section(conn, first_day: str, last_day: str, now: datetime) -> list[str]:
    states = latest_states(conn, alive_runs(conn, now))
    articles = [a for a in rows(conn, "SELECT id, sentence, companies, created_at FROM articles ORDER BY id")
                if first_day <= clock.today_local(clock.parse_utc(a["created_at"])) <= last_day]
    out = [f"\nProcessing of the {len(articles)} article(s) saved in this period:"]
    for stage, title in STAGES[:3]:
        out.append(counts_line(title, Counter(article_state(states, stage, a) for a in articles)))
    tag_rows = [r for (stage, _), r in states.items()
                if stage == "tags" and first_day <= clock.today_local(clock.parse_utc(r["created_at"])) <= last_day]
    found = Counter(r["status"] for r in tag_rows)
    needs_you = sum(r["reason"] == "needs_you" for r in tag_rows)
    out.append(counts_line("Tag classification (names touched)", found) + (f" ({needs_you} wait for your /tag)" if needs_you else ""))
    every = {a["id"]: a for a in rows(conn, "SELECT id, sentence, companies FROM articles")}
    open_counts = []
    for stage, title in STAGES:
        items = [(key, r) for (s, key), r in states.items() if s == stage]
        status = Counter(article_state(states, stage, every[key]) if stage != "tags" else r["status"] for key, r in items)
        stuck = [f"{status[k]} {label}" for k, label in (("pending", "pending"), ("failed", "failed")) if status[k]]
        if stuck:
            open_counts.append(f"  {title}: {', '.join(stuck)}")
    out.append("Open now, any age:" if open_counts else "Open now, any age: nothing pending or failed.")
    out += open_counts
    skipped = rows(conn, "SELECT run_id, reason, created_at FROM eye_processing WHERE article_id IS NULL AND tag IS NULL"
                         " AND status = 'not_attempted' ORDER BY id")
    skipped = [r for r in skipped if first_day <= clock.today_local(clock.parse_utc(r["created_at"])) <= last_day]
    for reason, number in sorted(Counter(r["reason"] for r in skipped).items()):
        out.append(f"  A stage did not run in {len({r['run_id'] for r in skipped if r['reason'] == reason})} pass(es): {why(reason)}.")
    return out


# --- errors ---------------------------------------------------------------------------------------------------------------

def error_section(conn, first_day: str, last_day: str, now: datetime) -> list[str]:
    alive = alive_runs(conn, now)
    scans = scans_between(conn, first_day, last_day)
    out = ["\nSources not fully read:"]
    bad = [(s, state_of(s, alive)) for s in scans]
    bad = [(s, state) for s, state in bad if state not in ("complete", "in_progress")]
    out += shown([f"  {when(s['created_at']):%Y-%m-%d %H:%M} {source_line(conn, s, state)}" for s, state in reversed(bad)]) or ["  none"]
    ids = [s["id"] for s in scans]
    failed = rows(conn,
                  "SELECT i.recorded_at, i.reason, i.http_status, i.url_id, u.safe_url, u.site, u.url_key"
                  f" FROM eye_items i JOIN eye_urls u ON u.id = i.url_id WHERE i.result = 'failed' AND i.scan_id IN ({','.join('?' * len(ids))})"
                  " ORDER BY i.id DESC", ids) if ids else []
    past, seen = history(conn), seen_keys(conn)

    def since(f: dict) -> str:
        state = disposition(past[f["url_id"]])
        if state == COLLECTED:
            return "later: collected"
        if state in CLOSED:
            return f"later: closed without collection ({state})"
        if state in ("text_missing", "empty"):
            return f"still outstanding: a later attempt found the page {'cut' if state == 'text_missing' else 'empty'}"
        if (f["site"], f["url_key"]) in seen:
            return "later marked seen with no record of how"
        return "still outstanding"

    out.append("\nFailed pages:")
    out += shown([f"  {when(f['recorded_at']):%Y-%m-%d %H:%M} {f['safe_url']} — {why(f['reason'])}"
                  + (f" (HTTP {f['http_status']})" if f["http_status"] not in (None, 200) else "")
                  + f"; {since(f)}" for f in failed]) or ["  none"]
    out.append("\nProcessing failures (latest state):")
    problems = [(key, r) for key, r in latest_states(conn, alive).items()
                if r["status"] in ("failed", "unknown") and first_day <= clock.today_local(clock.parse_utc(r["created_at"])) <= last_day]
    lines = []
    for (stage, key), r in reversed(problems):
        what = f"tag '{key}'" if stage == "tags" else f"article #{key}"
        fate = "interrupted, result unknown" if r["status"] == "unknown" else (
            f"{why(r['reason'])}; {'will be tried again' if r['will_retry'] else 'will NOT be tried again'}")
        lines.append(f"  {stage}: {what} — {fate}")
    return out + (shown(lines) or ["  none"])


# --- the report -----------------------------------------------------------------------------------------------------------

def build(conn, mode: str, now: datetime | None = None) -> str:
    now = now or clock.now_utc()
    last = clock.today_local(now)
    first = last if mode == "today" else (datetime.fromisoformat(last).date() - timedelta(days=6)).isoformat()
    period = last if first == last else f"{first} … {last}"
    out = [f"EYE REPORT · {mode} · {period} (Istanbul)"]
    if dbmod.version(conn) < TRACKING_VERSION:
        return "\n".join(out + [f"This database is at version {dbmod.version(conn)}: passes are not recorded yet. Nothing is known."])
    if mode == "errors":
        out += error_section(conn, first, last, now)
    else:
        out += pass_section(conn, first, last, now)
        out += processing_section(conn, first, last, now)
    out += recovery_section(conn, first, last, now)
    out += open_section(conn)
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in ("today", "week", "errors"):
        print(USAGE)
        return 2
    conn = dbmod.connect_readonly()
    try:
        conn.execute("BEGIN")          # one picture of the database, even while a pass is writing
        print(build(conn, argv[0]))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
