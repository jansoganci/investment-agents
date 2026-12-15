"""Phase 3 commands (roadmap section 10.2): my money.

    /bought 10 KO 85.65 [2026-10-08] [fee] [again]   a `buy` row; confirmed buys start local tracking
    /sold 5 KO 92.10 [2026-10-08] [fee] [again]      a `sell` row; never more than I hold; at 0 in_portfolio = no and a card note

A repeat is refused: the same trade (kind, ticker, date, quantity, price, fee) entered in the last 10 minutes is taken for a
second "yes" to the same message, not a second trade (security audit 2026-11-07, T4). Two real, identical trades: add `again`.
    /keep KO 6 <reason>                      not selling: answers an open sell question (roadmap 10.6, D3); asked again in 6 months
    /gold 1 4689                             grams and the TL price per gram (a sale: minus grams) → `other_assets`
    /bes 8670 245000                         this month's BES payment and the BES total (TL) → `other_assets`
    /portfolio                               the portfolio block (information)

"Are you sure?" checks (roadmap, "AI auditor" table, Hermes commands): a buy or sale price more than 20% from that day's close;
a gold price more than 20% from that day's world gram price in TL; a BES total more than 50% from the last one. The preview shows
the warning; nothing changes until my `yes`. An unknown ticker is refused. `/undo` marks the row `void`, never deletes it.
"""

from __future__ import annotations

import re
import sqlite3

from shared import clock, drive
from shared.commands import UNDO, Applied, Command, Plan, Refused, register
from shared.commands.stocks import _card_note, _stock

PRICE_GAP = 0.20
BES_GAP = 0.50
CLOSE_MAX_GAP_DAYS = 5  # "that day's close": the close of that day, or of the last trading day before it
REPEAT_MINUTES = 10     # the same trade again within this time is taken for a repeated "yes"


def _num(text: str, what: str) -> float:
    try:
        x = float(text.replace(",", ""))
    except ValueError:
        raise Refused(f"Not a number for {what}: {text!r}.") from None
    if x != x or x in (float("inf"), float("-inf")):
        raise Refused(f"Not a number for {what}: {text!r}.")
    return x


def _trade_args(name: str, args: list[str]) -> tuple[float, str, float, str, float, bool]:
    usage = f"/{name} 10 KO 85.65 [YYYY-MM-DD] [fee] [again]"
    again = bool(args) and args[-1].lower() == "again"
    if again:
        args = args[:-1]
    if not 3 <= len(args) <= 5:
        raise Refused(f"usage: {usage}")
    qty = _num(args[0], "the quantity")
    if not re.fullmatch(r"[A-Za-z0-9.\-]{1,10}", args[1]):
        raise Refused(f"usage: {usage}")
    ticker = args[1].upper()
    price = _num(args[2], "the price")
    day, fee = clock.today_local(), 0.0
    for extra in args[3:]:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", extra):
            day = extra
        else:
            fee = _num(extra, "the fee")
    if qty <= 0 or price <= 0 or fee < 0:
        raise Refused("The quantity and the price must be above 0, the fee 0 or more.")
    try:
        from datetime import date

        date.fromisoformat(day)
    except ValueError:
        raise Refused(f"Not a date: {day} (YYYY-MM-DD).") from None
    if day > clock.today_local():
        raise Refused(f"{day} is in the future.")
    return qty, ticker, price, day, fee, again


def _repeat_check(conn, name: str, kind: str, stock: dict, day: str, qty: float, price: float, fee: float) -> None:
    """Refuse the same trade entered in the last REPEAT_MINUTES (a second "yes" to the same message)."""
    from datetime import timedelta

    since = clock.utc_iso(clock.now_utc() - timedelta(minutes=REPEAT_MINUTES))
    row = conn.execute("SELECT command_id, created_at FROM holdings WHERE kind=? AND stock_id=? AND date=? AND quantity=? "
                       "AND price=? AND fee=? AND void=0 AND created_at >= ? ORDER BY id DESC LIMIT 1",
                       (kind, stock["id"], day, qty, price, fee, since)).fetchone()
    if row:
        raise Refused(f"This looks like a repeat: the same {kind} was recorded a moment ago (change #{row[0]}). "
                      f"Nothing was written. If it is a second, real trade, add the word again: "
                      f"{name} {qty:g} {stock['ticker']} {price:g} {day} again")


def _price_check(conn, ticker: str, day: str, price: float) -> str:
    from agents.portfolio.marketdata import Series

    series = Series(conn, ticker, day)
    got = series.close_on(day, CLOSE_MAX_GAP_DAYS)
    if got is None:
        return f"no close of {ticker} is stored for {day}: the price is not checked"
    close = got[1] * series.day_factor(got[0])  # in the shares of that day
    gap = price / close - 1
    if abs(gap) > PRICE_GAP:
        return f"⚠ ${price:,.2f} is {gap:+.0%} from {ticker}'s close on {got[0]} (${close:,.2f}) — are you sure?"
    return f"price checked: {gap:+.1%} from {ticker}'s close on {got[0]} (${close:,.2f})"


def _known(conn, ticker: str) -> dict:
    stock = _stock(conn, ticker)
    if stock is None:
        raise Refused(f"{ticker} is not in the system: an unknown ticker is refused (/watch {ticker} first).")
    return stock


def _held(conn, stock_id: int, rows=None, upto=None) -> float:
    from agents.portfolio import ledger

    return ledger.quantity(conn, stock_id, upto, rows)


def _negative(conn, rows) -> list[tuple[str, str, float]]:
    from agents.portfolio import ledger

    return ledger.replay(conn, None, rows).negative


def _set_in_portfolio(conn, stock: dict, number: int, why: str, undone: int | None = None,
                      watch_change: tuple[str, str] | None = None) -> str:
    """in_portfolio from the ledger now; a card note when it changes. Returns a short line or ''.
    At 0 an open sell question closes as sold; the undo of that sale (`undone`) opens it again (roadmap 10.6, D3)."""
    from shared import sell_questions

    now = "yes" if _held(conn, stock["id"]) > 1e-9 else "no"
    asked = sell_questions.live(conn, stock["id"])
    sell_questions.after_position_change(conn, stock["id"], now == "yes", number, undone)
    closed = " The sell question is closed (sold)." if asked and now == "no" else ""
    old = conn.execute("SELECT in_portfolio FROM stocks WHERE id=?", (stock["id"],)).fetchone()[0]
    changes, header = [], {}
    if now != old:
        conn.execute("UPDATE stocks SET in_portfolio=? WHERE id=?", (now, stock["id"]))
        header["in_portfolio"] = now
        changes.append(f"In portfolio: {old} → {now} ({why}, change #{number})")
    if watch_change:
        previous, target = watch_change
        header["status"] = target
        changes.append(f"Status: {previous} → {target} ({why}, change #{number})")
    if changes:
        _card_note(stock["ticker"], ". ".join(changes), header)
    return ((f" In portfolio: {now}." if now != old else "") + closed
            + (f" Local status: {watch_change[1]}." if watch_change else ""))


VERDICT_NAMES = {"peg": "PEG", "lynch_dividend_ratio": "Lynch ratio", "fcf_yield": "FCF yield"}


def second_look(stock: dict) -> list[str]:
    """E3 (roadmap 10.6): one more look before a buy, from the card's newest analysis: the grade, the price line and the open
    warnings. It blocks nothing. Buffett: "Next time I'll call Charlie" (2013)."""
    from agents.analysis import card

    path = drive.find_card(stock["ticker"])
    last = card.last_fundamental(path.read_text(encoding="utf-8")) if path is not None else None
    if last is None:
        return ["second look: no analysis on the card yet (grade, price line and warnings unknown)"]
    day, data = last
    text = path.read_text(encoding="utf-8")
    grade = f"grade {data.get('grade') or stock.get('grade') or '?'}"
    if data.get("lynch_type"):
        grade += f" ({data['lynch_type']})"
    verdict = ((data.get("price") or {}).get("verdict") or {})
    price = ", ".join(f"{name} {verdict[k]}" for k, name in VERDICT_NAMES.items()
                      if verdict.get(k) and verdict[k] != "not_computed") or "not computed"
    closed = card.closed_warnings(text)
    open_ = [w for w in (data.get("warnings") or []) if w.get("flag_status", "open") == "open" and w.get("code") not in closed]
    warnings = "; ".join(f"{w.get('code')} {w.get('name')}: {w.get('detail')}" for w in open_) or "none"
    return [f"second look (card of {day}): {grade} · price line: {price}", f"open warnings: {warnings}"]


def _bought(conn, args):
    qty, ticker, price, day, fee, again = _trade_args("bought", args)
    stock = _known(conn, ticker)
    if not again:
        _repeat_check(conn, "bought", "buy", stock, day, qty, price, fee)
    total = qty * price + fee
    preview = [f"a buy row: {qty:g} {ticker} at ${price:,.2f} on {day}" + (f" + fee ${fee:,.2f}" if fee else "")
               + f" = ${total:,.2f}",
               _price_check(conn, ticker, day, price)]
    if _held(conn, stock["id"]) <= 1e-9:
        preview.append(f"{ticker} goes into the portfolio (in_portfolio: yes) and a dated note on its card")
    auto = stock["status"] != "watching"
    if auto:
        preview.append(f"{ticker}: {stock['status']} → watching locally, including future filing checks. "
                       "Selling will not end tracking. No immediate analysis.")
    preview += second_look(stock)

    def apply(conn: sqlite3.Connection, number: int) -> Applied:
        cur = conn.execute("INSERT INTO holdings (kind, stock_id, date, quantity, price, fee, command_id, created_at) "
                           "VALUES ('buy', ?, ?, ?, ?, ?, ?, ?)", (stock["id"], day, qty, price, fee, number, clock.utc_iso()))
        if auto:
            conn.execute("UPDATE stocks SET manual_status=status, auto_watch_from=?, status='watching' WHERE id=?",
                         (number, stock["id"]))
        extra = _set_in_portfolio(conn, stock, number, "/bought",
                                  watch_change=(stock["status"], "watching") if auto else None)
        return Applied(f"Buy recorded: {qty:g} {ticker} at ${price:,.2f} on {day} (${total:,.2f}).{extra}", "holdings",
                       cur.lastrowid)

    return Plan(preview, ["bought", *args], apply)


def _sold(conn, args):
    qty, ticker, price, day, fee, again = _trade_args("sold", args)
    stock = _known(conn, ticker)
    if not again:
        _repeat_check(conn, "sold", "sell", stock, day, qty, price, fee)
    have = _held(conn, stock["id"], upto=day)
    if qty > have + 1e-9:
        raise Refused(f"You hold {have:g} {ticker} on {day}; a sale of {qty:g} is more than that.")
    from agents.portfolio import ledger

    rows = ledger.user_rows(conn) + [{"id": 10**12, "kind": "sell", "stock_id": stock["id"], "ticker": ticker, "date": day,
                                      "quantity": qty, "price": price, "fee": fee}]
    if _negative(conn, rows):
        raise Refused(f"With this sale a later sale of {ticker} would be more than you hold; check the dates.")
    preview = [f"a sale row: {qty:g} {ticker} at ${price:,.2f} on {day}" + (f" − fee ${fee:,.2f}" if fee else "")
               + f" = ${qty * price - fee:,.2f}",
               _price_check(conn, ticker, day, price)]
    left = _held(conn, stock["id"], rows)
    if left <= 1e-9:
        preview.append(f"the {ticker} position reaches 0: in_portfolio: no and a dated note on its card")
        from shared import sell_questions

        if sell_questions.live(conn, stock["id"]):
            preview.append(f"the open sell question of {ticker} closes as sold")

    def apply(conn: sqlite3.Connection, number: int) -> Applied:
        cur = conn.execute("INSERT INTO holdings (kind, stock_id, date, quantity, price, fee, command_id, created_at) "
                           "VALUES ('sell', ?, ?, ?, ?, ?, ?, ?)", (stock["id"], day, qty, price, fee, number, clock.utc_iso()))
        extra = _set_in_portfolio(conn, stock, number, "/sold")
        return Applied(f"Sale recorded: {qty:g} {ticker} at ${price:,.2f} on {day}; {left:g} left.{extra}", "holdings",
                       cur.lastrowid)

    return Plan(preview, ["sold", *args], apply)


def _undo_trade(conn, log: dict):
    from agents.portfolio import ledger

    row = conn.execute("SELECT h.stock_id, s.ticker, h.void FROM holdings h JOIN stocks s ON s.id = h.stock_id WHERE h.id=?",
                       (log["target_id"],)).fetchone()
    if row is None or row[2]:
        raise Refused(f"Change #{log['id']}: its ledger row is not there or already void.")
    sid, ticker, _ = row
    rows = [r for r in ledger.user_rows(conn) if r["id"] != log["target_id"]]
    if ledger.replay(conn, None, rows).negative:
        raise Refused(f"Without change #{log['id']} a later sale of {ticker} would be more than you hold; undo that sale first.")
    stock = {"id": sid, "ticker": ticker}

    # Undo the automatic transition only when the last effective buy in this watch period is undone.
    prior, first = conn.execute("SELECT manual_status, auto_watch_from FROM stocks WHERE id=?", (sid,)).fetchone()
    restore = (log["command"] == "bought" and first is not None and log["id"] >= first and
               not conn.execute("SELECT 1 FROM holdings WHERE stock_id=? AND kind='buy' AND void=0 "
                                "AND command_id>=? AND id<>?", (sid, first, log["target_id"])).fetchone())

    def do(conn, undo_id):
        conn.execute("UPDATE holdings SET void=1, voided_by=? WHERE id=?", (undo_id, log["target_id"]))
        if restore:
            conn.execute("UPDATE stocks SET status=manual_status, manual_status=NULL, auto_watch_from=NULL WHERE id=?", (sid,))
        return _set_in_portfolio(conn, stock, undo_id, f"/undo of change #{log['id']}", undone=log["id"],
                                 watch_change=("watching", prior) if restore else None).strip()

    preview = ["the ledger row is marked void and kept; nothing is deleted",
               f"{ticker}: in_portfolio is set again from the ledger (a dated card note if it changes)"]
    if restore:
        preview.append(f"{ticker}: local tracking goes back to {prior}")
    return preview, do


UNDO["bought"] = _undo_trade
UNDO["sold"] = _undo_trade


# --- gold and BES ----------------------------------------------------------------------------------------------------

def _rate(conn, day: str) -> tuple[str, float]:
    from agents.portfolio.marketdata import usdtry_on

    got = usdtry_on(conn, day)
    if got is None:
        raise Refused("No USD/TRY rate is stored yet; run the price job first (uv run python -m shared.prices).")
    return got


def _grams(conn) -> float:
    return conn.execute("SELECT coalesce(sum(grams), 0) FROM other_assets WHERE kind='gold' AND void=0").fetchone()[0]


def _gold(conn, args):
    from agents.portfolio.marketdata import gold_gram_usd

    if len(args) != 2:
        raise Refused("usage: /gold 1 4689   (grams, TL per gram; a sale: minus grams)")
    grams, price = _num(args[0], "the grams"), _num(args[1], "the TL price per gram")
    if grams == 0 or price <= 0:
        raise Refused("The grams must not be 0 and the price must be above 0.")
    day = clock.today_local()
    rate_day, rate = _rate(conn, day)
    have = _grams(conn)
    if have + grams < -1e-9:
        raise Refused(f"You hold {have:g} g of gold; a sale of {-grams:g} g is more than that.")
    usd = grams * price / rate
    what = "purchase" if grams > 0 else "sale"
    preview = [f"a gold {what}: {abs(grams):g} g at {price:,.2f} TL/g on {day} = {abs(grams) * price:,.2f} TL "
               f"= ${abs(usd):,.2f} (USD/TRY {rate:.4f} of {rate_day})"]
    world = gold_gram_usd(conn, day)
    if world is None:
        preview.append("no world gold price is stored: the price is not checked")
    else:
        gram_try = world[1] * rate
        gap = price / gram_try - 1
        preview.append((f"⚠ {price:,.2f} TL/g is {gap:+.0%} from the world gram price on {world[0]} ({gram_try:,.2f} TL) — "
                        "are you sure?") if abs(gap) > PRICE_GAP else
                       f"price checked: {gap:+.1%} from the world gram price on {world[0]} ({gram_try:,.2f} TL; a bank "
                       "sells a little higher)")

    def apply(conn, number):
        cur = conn.execute("INSERT INTO other_assets (kind, date, grams, price_try, usdtry, command_id, created_at) "
                           "VALUES ('gold', ?, ?, ?, ?, ?, ?)", (day, grams, price, rate, number, clock.utc_iso()))
        return Applied(f"Gold {what} recorded: {abs(grams):g} g at {price:,.2f} TL/g ({have + grams:g} g now).",
                       "other_assets", cur.lastrowid)

    return Plan(preview, ["gold", *args], apply)


def _undo_gold(conn, log: dict):
    row = conn.execute("SELECT grams, void FROM other_assets WHERE id=?", (log["target_id"],)).fetchone()
    if row is None or row[1]:
        raise Refused(f"Change #{log['id']}: its row is not there or already void.")
    if _grams(conn) - row[0] < -1e-9:
        raise Refused(f"Without change #{log['id']} your gold would be below 0 g; undo the later sale first.")

    def do(conn, undo_id):
        conn.execute("UPDATE other_assets SET void=1, voided_by=? WHERE id=?", (undo_id, log["target_id"]))
        return ""

    return ["the row is marked void and kept; nothing is deleted"], do


UNDO["gold"] = _undo_gold


def _bes(conn, args):
    if len(args) != 2:
        raise Refused("usage: /bes 8670 245000   (this month's payment, the BES total; TL)")
    payment, total = _num(args[0], "the payment"), _num(args[1], "the BES total")
    if payment < 0 or total <= 0:
        raise Refused("The payment must be 0 or more and the total above 0.")
    day = clock.today_local()
    rate_day, rate = _rate(conn, day)
    preview = [f"a BES row on {day}: payment {payment:,.2f} TL · total {total:,.2f} TL = ${total / rate:,.2f} "
               f"(USD/TRY {rate:.4f} of {rate_day})"]
    last = conn.execute("SELECT total_try, date FROM other_assets WHERE kind='bes' AND void=0 ORDER BY date DESC, id DESC "
                        "LIMIT 1").fetchone()
    if last and abs(total / last[0] - 1) > BES_GAP:
        preview.append(f"⚠ the total is {total / last[0] - 1:+.0%} from the last one ({last[0]:,.2f} TL on {last[1]}) — "
                       "are you sure?")

    def apply(conn, number):
        cur = conn.execute("INSERT INTO other_assets (kind, date, payment_try, total_try, usdtry, command_id, created_at) "
                           "VALUES ('bes', ?, ?, ?, ?, ?, ?)", (day, payment, total, rate, number, clock.utc_iso()))
        return Applied(f"BES recorded: payment {payment:,.2f} TL · total {total:,.2f} TL.", "other_assets", cur.lastrowid)

    return Plan(preview, ["bes", *args], apply)


def _portfolio(conn, args):
    from agents.portfolio import run

    if args:
        raise Refused("usage: /portfolio")
    return run.on_demand(conn)


# --- an unanswered sell suggestion (roadmap 10.6, D3) ----------------------------------------------------------------

def _keep(conn, args):
    """keep KO 6 <reason>: "not selling, because …, ask again in 6 months". A dated card note; the question comes back then."""
    from agents.analysis.sell import TRIGGERS
    from shared import sell_questions

    usage = "usage: /keep KO 6 <why you are not selling>   (months: 1 to 24)"
    if len(args) < 3 or not re.fullmatch(r"[A-Za-z0-9.\-]{1,10}", args[0]) or not args[1].isdigit():
        raise Refused(usage)
    ticker, months, reason = args[0].upper(), int(args[1]), " ".join(args[2:]).strip()
    lo, hi = sell_questions.MONTHS
    if not lo <= months <= hi:
        raise Refused(f"Months must be {lo} to {hi}. " + usage)
    stock = _known(conn, ticker)
    q = sell_questions.live(conn, stock["id"])
    if q is None or stock["in_portfolio"] != "yes":
        raise Refused(f"{ticker} has no open sell question.")
    day = clock.today_local()
    again = sell_questions.add_months(day, months)
    what = f"sell suggestion of {q['opened']} ({TRIGGERS[q['trigger']]})"
    note = f"Not selling ({what}): {reason}. Asked again on {again} (in {months} month{'s' if months != 1 else ''})."
    preview = [f"a dated note on the card of {ticker}: {note}",
               f"the sell question of {ticker} leaves the Wednesday message until {again}"]
    before = {k: q[k] for k in ("id", "status", "keep_reason", "kept_on", "ask_again", "keep_command")} | {"ticker": ticker}

    def apply(conn, number):
        conn.execute("UPDATE sell_questions SET status = 'kept', keep_reason = ?, kept_on = ?, ask_again = ?, keep_command = ? "
                     "WHERE id = ?", (reason, day, again, number, q["id"]))
        conn.execute("INSERT INTO card_entries (stock_id, date, record, who, source, command_id, created_at) "
                     "VALUES (?, ?, 'note', 'user', '/keep', ?, ?)", (stock["id"], day, number, clock.utc_iso()))
        _card_note(ticker, note, {"last_entry": day})  # the card last
        conn.execute("UPDATE stocks SET last_entry = ? WHERE id = ?", (day, stock["id"]))
        return Applied(f"{ticker}: not selling, noted on the card. The question comes back on {again}.", "sell_questions", q["id"],
                       before=before)

    return Plan(preview, ["keep", ticker, str(months), *reason.split()], apply)


def _undo_keep(conn, log: dict):
    before = log["before"] or {}
    row = conn.execute("SELECT keep_command, status FROM sell_questions WHERE id = ?", (before.get("id"),)).fetchone()
    if row is None or row[0] != log["id"] or row[1] != "kept":
        raise Refused(f"Change #{log['id']}: a later answer or sale replaced it; nothing to undo.")
    ticker = before["ticker"]
    stock = _stock(conn, ticker)

    def do(conn, undo_id):
        conn.execute("UPDATE sell_questions SET status = ?, keep_reason = ?, kept_on = ?, ask_again = ?, keep_command = ? WHERE id = ?",
                     (before["status"], before["keep_reason"], before["kept_on"], before["ask_again"], before["keep_command"],
                      before["id"]))
        day = clock.today_local()
        conn.execute("INSERT INTO card_entries (stock_id, date, record, who, source, command_id, created_at) "
                     "VALUES (?, ?, 'note', 'user', '/undo', ?, ?)", (stock["id"], day, undo_id, clock.utc_iso()))
        _card_note(ticker, f"Change #{log['id']} withdrawn (/undo): the \"not selling\" note above no longer stands; the sell "
                           f"question is asked again (change #{undo_id})", {"last_entry": day})
        return "The sell question is asked again."

    return [f"a dated note on the card of {ticker}: the \"not selling\" answer is withdrawn; nothing is deleted",
            f"the sell question of {ticker} is asked again on Wednesday"], do


UNDO["keep"] = _undo_keep


register(Command("portfolio", "Holdings, benchmark against SPY and gold, total wealth", "/portfolio", phase=3,
                 info=_portfolio))
register(Command("bought", "Record a buy: quantity, ticker, price", "/bought 10 KO 85.65", changes=True, phase=3,
                 plan=_bought))
register(Command("sold", "Record a sale: quantity, ticker, price", "/sold 5 KO 92.10", changes=True, phase=3, plan=_sold))
register(Command("keep", "Not selling: answer a sell suggestion, ask again in N months", "/keep KO 6 <reason>", changes=True,
                 phase=3, plan=_keep))
register(Command("gold", "Record a gold purchase: grams and TL price per gram", "/gold 1 4689", changes=True, phase=3,
                 plan=_gold))
register(Command("bes", "Record this month's BES payment and the BES total (TL)", "/bes 8670 245000", changes=True,
                 phase=3, plan=_bes))
