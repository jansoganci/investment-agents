"""The Wednesday message: everything that waits for me (my decision, 2026-11-01; redesigned with D3, 2026-12-13), code only, read
from the database.

    uv run python -m shared.open_items             Hermes runs it on Wednesday 20:00 Turkey time (docs/SCHEDULE.md)
    uv run python -m shared.open_items --day 2026-11-04

Layout (roadmap 10.6, D3; rule 57): a title with the count and one line with the count of each kind, then the blocks in this order:
sell suggestions waiting for my answer (always first) · figures SEC does not have (my holdings, the stocks I watch, the candidates;
a question about a candidate I do not watch drops after 4 weeks, or at once when I archive it) · names to match (waiting tags) ·
other (documents for non-US companies, subsectors, unclear grades, archive reminders) · and last "Resolved since last time",
compared with the list saved the week before. Each block names its command once. The message is never cut: Hermes sends a long one
in parts. The commands are written without the slash (Hermes takes "/…" as its own command)."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta

from shared import clock, drive, notify, runlog, sell_questions, summary
from shared import db as dbmod
from agents.analysis import ask
from agents.analysis.sell import TRIGGERS

DROP_AFTER_DAYS = 28            # a question about a candidate I do not watch
SECTIONS = ("My holdings", "Stocks I watch", "Candidates")
CLOSED_WHY = {"sold": "sold", "trigger_gone": "its trigger is gone", "replaced": "a new suggestion replaced it"}


@dataclass
class Items:
    sell: list = field(default_factory=list)          # [(key, [lines])]
    missing: dict = field(default_factory=dict)       # section → {ticker: [(key, {year, figure, name, where, command})]}
    tags: list = field(default_factory=list)           # [(key, line)]
    other: list = field(default_factory=list)          # lines (documents wanted, subsectors, unclear grades, archive reminders)
    other_n: int = 0                                   # how many of those lines are items (a heading is not one)
    hidden: int = 0                                    # candidate questions older than 4 weeks (not shown)
    has_candidates: bool = False

    def figures(self) -> int:
        return sum(len(rows) for per in self.missing.values() for rows in per.values())

    def keys(self) -> set[str]:
        out = {key for per in self.missing.values() for rows in per.values() for key, _ in rows}
        return out | {key for key, _ in self.tags} | {key for key, _ in self.sell}

    def count(self) -> int:
        return len(self.keys()) + self.other_n


def _section_of(status: str, in_portfolio: str) -> str | None:
    if in_portfolio == "yes":
        return SECTIONS[0]
    return {"watching": SECTIONS[1], "candidate": SECTIONS[2]}.get(status)      # archived → None: not asked any more


def _sell_item(q: dict, day: str) -> tuple[str, list[str]]:
    t = q["ticker"]
    waited = (date.fromisoformat(day) - date.fromisoformat(q["opened"])).days
    head = f"{t} · {TRIGGERS[q['trigger']]} · open since {q['opened']} ({waited} days)"
    lines = [head]
    if q["status"] == "kept":
        lines.append(f"  On {q['kept_on']} you kept it: {q['keep_reason']}")
    lines += [f"  sold → sold <qty> {t} <price>", f"  keep → keep {t} <months> <reason>"]
    return f"sell|{t}|{q['id']}", lines


def collect(conn, day: str | None = None) -> Items:
    day = day or clock.today_local()
    limit = (date.fromisoformat(day) - timedelta(days=DROP_AFTER_DAYS)).isoformat()
    items = Items()
    items.sell = [_sell_item(q, day) for q in sell_questions.waiting(conn, day)]
    for row in ask.pending(conn):
        stock = conn.execute("SELECT status, in_portfolio FROM stocks WHERE id = ?", (row["stock_id"],)).fetchone()
        section = _section_of(*stock)
        if section is None:
            continue
        created = conn.execute("SELECT created_at FROM missing_data WHERE id = ?", (row["id"],)).fetchone()[0] or ""
        if section == SECTIONS[2] and created[:10] < limit:
            items.hidden += 1
            continue
        items.has_candidates |= section == SECTIONS[2]
        name, _why, where = ask._help(row["figure"])
        year = row["year"] or "?"
        cmd_year = year[4:] if year.startswith("TTM ") else year
        ttm = "TTM " if year.startswith("TTM ") else ""
        info = {"year": year, "figure": row["figure"], "name": name, "where": where,
                "command": f"data {row['ticker']} {ttm}{cmd_year} {row['figure']}"}
        key = f"missing|{row['ticker']}|{year}|{row['figure']}"
        items.missing.setdefault(section, {}).setdefault(row["ticker"], []).append((key, info))
    for tag, note in conn.execute("SELECT tag, note FROM tags WHERE status = 'waiting' ORDER BY id"):
        items.tags.append((f"tag|{tag}", f"  {tag} · {note or 'the SEC check did not confirm it'}"))
    _carded, non_us = summary.counter_lines(conn)
    if non_us:
        items.other.append("Non-US companies mentioned a lot (no card: the system has no filings for them). For each, please find and "
                           "send the last annual report, the last interim report and the latest investor presentation:")
        items.other += non_us
        items.other_n += len(non_us)
    subsectors = [line.replace(" — add one with /subsector add", " — add one with: subsector add")
                  for line in summary.tag_questions(conn) if "fit no approved subsector" in line]
    items.other += subsectors
    unclear = [r[0] for r in conn.execute("SELECT ticker FROM stocks WHERE status = 'watching' AND grade = 'unclear' ORDER BY ticker")]
    if unclear:
        items.other.append("Grade unclear: " + ", ".join(unclear))
    reminders = [line.replace("/archive ", "archive ") for line in summary.archive_reminders(conn)]
    items.other += reminders
    items.other_n += len(subsectors) + len(unclear) + len(reminders)
    return items


def _resolved(conn, previous: set[str], current: set[str]) -> list[str]:
    """The items of last time that are closed now (not just hidden): a figure no longer open, a tag no longer waiting, a sell
    question answered or closed."""
    out = []
    for key in sorted(previous - current):
        kind, *rest = key.split("|")
        if kind == "missing":
            ticker, year, figure = rest
            still = conn.execute("SELECT 1 FROM missing_data m JOIN stocks s ON s.id = m.stock_id WHERE upper(s.ticker) = ? AND m.year = ? "
                                 "AND m.figure = ? AND m.status = 'open'", (ticker.upper(), year, figure)).fetchone()
            given = conn.execute("SELECT 1 FROM financials f JOIN stocks s ON s.id = f.stock_id WHERE upper(s.ticker) = ? AND f.figure = ? "
                                 "AND f.period_end = ? AND f.source = 'user' AND f.void = 0", (ticker.upper(), figure, year)).fetchone()
            if not still or given:
                out.append(f"{ticker} {year} {figure}")
        elif kind == "tag":
            row = conn.execute("SELECT status FROM tags WHERE tag = ?", (rest[0],)).fetchone()
            if row and row[0] != "waiting":
                out.append(f"tag {rest[0]}")
        elif kind == "sell":
            ticker, qid = rest
            row = conn.execute("SELECT q.status, q.closed_why, q.ask_again, s.in_portfolio, s.status FROM sell_questions q "
                               "JOIN stocks s ON s.id = q.stock_id WHERE q.id = ?", (int(qid),)).fetchone()
            if row is None:
                continue
            status, why, again, held, stock_status = row
            if status == "closed":
                out.append(f"{ticker} sell question ({CLOSED_WHY.get(why, why)})")
            elif status == "kept":
                out.append(f"{ticker} kept, asked again on {again}")
            elif held != "yes" or stock_status == "archived":
                out.append(f"{ticker} sell question ({'archived' if stock_status == 'archived' else 'no longer held'})")
    return out


def _previous(day: str) -> set[str]:
    folder = drive.weekly()
    files = sorted(f for f in folder.glob("*-open-items.json") if f.name[:10] < day) if folder.exists() else []
    if not files:
        return set()
    try:
        return set(json.loads(files[-1].read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _ticker_lines(ticker: str, rows: list[dict]) -> list[str]:
    """One stock's missing figures, grouped by figure (my decision, 2026-12-13: TTE alone took 27 lines, each with its whole
    command). One figure → one line with its command; more → a head line with the first command, then one line per figure
    with its years."""
    by_figure: dict[str, list[dict]] = {}
    for info in rows:
        by_figure.setdefault(info["figure"], []).append(info)
    if len(rows) == 1:
        i = rows[0]
        return [f"  {ticker} · {i['year']} {i['name']} ({i['where']}) → {i['command']}"]
    out = [f"  {ticker} · {len(rows)} figures · e.g. → {rows[0]['command']}"]
    for infos in by_figure.values():
        years = ", ".join(i["year"] for i in infos)
        out.append(f"    {infos[0]['name']}: {years} ({infos[0]['where']})")
    return out


def build(conn, day: str | None = None) -> tuple[list[str], Items]:
    day = day or clock.today_local()
    items = collect(conn, day)
    previous = _previous(day)
    resolved = _resolved(conn, previous, items.keys()) if previous else []
    n = items.count()
    if not n:
        lines = [f"WEDNESDAY · {day} · nothing waits for you"]
    else:
        lines = [f"WEDNESDAY · {day} · {_plural(n, 'thing waits', 'things wait')} for you"]
        kinds = [(len(items.sell), "sell question", "sell questions"), (items.figures(), "figure", "figures"),
                 (len(items.tags), "name", "names"), (items.other_n, "other", "other")]
        lines.append(" · ".join(_plural(k, one, many) for k, one, many in kinds if k))
    if items.sell:
        lines += ["", f"SELL SUGGESTIONS WAITING FOR YOUR ANSWER ({len(items.sell)})"]
        for _key, rows in items.sell:
            lines += rows
        lines.append("A partial sale keeps the question open; it closes when the position reaches 0.")
    if items.missing:
        lines += ["", f"FIGURES SEC DOES NOT HAVE ({items.figures()}) · never counted as zero",
                  "Write: data TICKER YEAR FIGURE <value, e.g. 0.25bn>"]
        for section in SECTIONS:
            per = items.missing.get(section)
            if not per:
                continue
            lines.append(section)
            for ticker, rows in sorted(per.items()):
                lines += _ticker_lines(ticker, [info for _key, info in rows])
    if items.tags:
        lines += ["", f"NAMES TO MATCH ({len(items.tags)}) · which stock is each name?",
                  "Write: tag NAME company <TICKER>  (or: tag NAME company non-us)"] + [line for _k, line in items.tags]
    if items.other:
        lines += ["", f"OTHER ({items.other_n})"] + [line if line.startswith(("-", "Non-US", "Grade", "Archive")) else f"- {line}"
                                                      for line in items.other]
    if items.has_candidates or items.hidden:
        lines += ["", f"A question about a candidate I do not watch drops after {DROP_AFTER_DAYS // 7} weeks"
                      + (f" ({items.hidden} dropped this time)" if items.hidden else "")
                      + "; to drop one now, write: archive <TICKER>."]
    if resolved:
        lines += ["", f"Resolved since last time: {len(resolved)} ({', '.join(resolved[:8])}{' …' if len(resolved) > 8 else ''})"]
    return lines, items


def save(day: str, lines: list[str], items: Items):
    folder = drive.weekly()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{day}-open-items.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / f"{day}-open-items.json").write_text(json.dumps(sorted(items.keys())), encoding="utf-8")
    return path


def run(day: str | None = None) -> str:
    day = day or clock.today_local()
    conn = dbmod.connect()
    try:
        lines, items = build(conn, day)
    finally:
        conn.close()
    try:
        save(day, lines, items)
    except Exception as exc:  # noqa: BLE001 — a Drive problem must not hide the message
        lines.append(f"(the list could not be saved to Drive: {exc})")
    return notify.message(lines[0], lines[1:], cut=False)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    day = None
    if argv[:1] == ["--day"] and len(argv) == 2:
        day = argv[1]
    elif argv:
        print("usage: python -m shared.open_items [--day YYYY-MM-DD]")
        return 2
    return runlog.job_main("open_items", lambda _run: run(day))


if __name__ == "__main__":
    sys.exit(main())
