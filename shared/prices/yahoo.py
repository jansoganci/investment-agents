"""Yahoo Finance through the `yfinance` library (decision 2026-10-06; roadmap, "After the first real-model run"): daily closes, split and
dividend history, the ready-made market value, FX.

    chart(symbol, range_, interval)  → the answer in Yahoo's chart format (closes, adjusted closes, dividends, splits)
    parse_chart(raw)                 → {currency, price, rows, dividends, splits}
    quotes(symbols)                  → {symbol: {marketCap, currency, regularMarketPrice}}
    market_values(symbols)           → {symbol: market value in USD or None} (Yahoo's own figure; decision 2026-10-05)

Yahoo has no official API and answers plain scripts with HTTP 429; `yfinance` behaves like a browser. Requests are spaced and a
"too many requests" answer is retried a few times, then given up. Tests put a stand-in for `_yf()`.
"""

from __future__ import annotations

import math
import time
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from shared import source_inputs

SPACING = 1.0  # seconds between requests
RETRIES = 3

_last = 0.0


class YahooError(RuntimeError):
    pass


def _yf():
    import yfinance

    return yfinance


def _space() -> None:
    global _last
    wait = SPACING - (time.monotonic() - _last)
    if wait > 0:
        time.sleep(wait)
    _last = time.monotonic()


def _call(what: str, fn, *, archive_kind=None):
    """Run one yfinance call with spacing and a few retries when Yahoo says "too many requests"."""
    for attempt in range(RETRIES):
        _space()
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 — yfinance raises its own types; all become YahooError
            if archive_kind is not None:
                source_inputs.yahoo_error(what, archive_kind, exc)
            limited = "429" in str(exc) or "too many" in str(exc).lower() or type(exc).__name__ == "YFRateLimitError"
            if limited and attempt < RETRIES - 1:
                time.sleep(5 * 2 ** attempt)
                continue
            raise YahooError(f"Yahoo did not answer for {what} ({type(exc).__name__}: {exc})") from exc
    raise YahooError(f"Yahoo could not be reached for {what}")


def _num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def chart(symbol: str, range_: str = "10y", interval: str = "1d") -> dict:
    """Closes, adjusted closes, dividends and splits for `symbol`, in the shape of Yahoo's chart answer (`parse_chart` reads it)."""
    ticker = _yf().Ticker(symbol)
    df = _call(symbol, lambda: ticker.history(period=range_, interval=interval, auto_adjust=False, actions=True),
               archive_kind='chart')
    if df is None or len(df) == 0:
        source_inputs.yahoo_error(symbol, 'chart', {'type': 'EmptyHistory'})
        raise YahooError(f"Yahoo has no chart for {symbol}")
    try:
        info = _call(symbol, lambda: ticker.fast_info, archive_kind='chart_metadata')
        currency, tz_name = info["currency"], info["timezone"]
    except YahooError:
        currency, tz_name = None, None
    except (KeyError, TypeError) as exc:
        source_inputs.yahoo_error(symbol, 'chart_metadata', exc)
        currency, tz_name = None, None
    except Exception as exc:
        source_inputs.yahoo_error(symbol, 'chart_metadata', exc)
        source_inputs.yahoo_chart(symbol, range_, interval, df, None)
        raise
    index = list(df.index)
    tz_name = tz_name or str(getattr(df.index, "tz", None) or "") or None
    offset = int(index[-1].utcoffset().total_seconds()) if getattr(index[-1], "utcoffset", None) and index[-1].utcoffset() else 0
    stamps = [int(ts.timestamp()) for ts in index]
    closes = [_num(v) for v in df["Close"]]
    adj = [_num(v) for v in (df["Adj Close"] if "Adj Close" in df else df["Close"])]
    dividends, splits = {}, {}
    if "Dividends" in df:
        for st, v in zip(stamps, df["Dividends"]):
            if _num(v):
                dividends[str(st)] = {"date": st, "amount": float(v)}
    if "Stock Splits" in df:
        for st, v in zip(stamps, df["Stock Splits"]):
            if _num(v):
                splits[str(st)] = {"date": st, "numerator": float(v), "denominator": 1.0}  # 10.0 = 10 for 1; 0.125 = 1 for 8
    last = next((c for c in reversed(closes) if c is not None), None)
    result = {"meta": {"symbol": symbol, "currency": currency, "regularMarketPrice": last, "gmtoffset": offset,
                     "exchangeTimezoneName": tz_name, "instrumentType": None},
            "timestamp": stamps, "indicators": {"quote": [{"close": closes}], "adjclose": [{"adjclose": adj}]},
            "events": {"dividends": dividends, "splits": splits}}
    source_inputs.yahoo_chart(symbol, range_, interval, df, result)
    return result


def _day(ts: int, zone: tzinfo) -> str:
    return datetime.fromtimestamp(ts, zone).date().isoformat()


def _ratio(event: dict) -> float | None:
    """numerator / denominator, or None when Yahoo's numbers cannot make a ratio (`validate.clean` then reports it)."""
    num, den = _num(event.get("numerator")), _num(event.get("denominator"))
    return num / den if num is not None and den else None


def parse_chart(raw: dict) -> dict:
    meta = raw.get("meta", {})
    # gmtoffset describes the last bar only. Resolve each timestamp in
    # exchange time and keep the fixed offset only for older unnamed charts.
    name = meta.get("exchangeTimezoneName")
    try:
        zone = ZoneInfo(name) if name else timezone(timedelta(seconds=int(meta.get("gmtoffset") or 0)))
    except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
        raise YahooError("Invalid exchange time zone in price history") from exc
    stamps = raw.get("timestamp") or []
    quote = ((raw.get("indicators") or {}).get("quote") or [{}])[0]
    adj = ((raw.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose") or [None] * len(stamps)
    closes = quote.get("close") or [None] * len(stamps)
    if len(closes) != len(stamps) or len(adj) != len(stamps):
        raise YahooError("Price history arrays differ in length (timestamps, closes, adjusted closes)")
    rows = [(_day(ts, zone), c, a) for ts, c, a in zip(stamps, closes, adj) if c is not None]
    events = raw.get("events") or {}
    dividends = sorted(((_day(int(v["date"]), zone), _num(v.get("amount"))) for v in (events.get("dividends") or {}).values()),
                       key=lambda e: e[0])
    splits = sorted(((_day(int(v["date"]), zone), _ratio(v)) for v in (events.get("splits") or {}).values()),
                    key=lambda e: e[0])
    return {"symbol": meta.get("symbol"), "currency": meta.get("currency"), "price": meta.get("regularMarketPrice"),
            "rows": rows, "dividends": dividends, "splits": splits}


def next_earnings(symbol: str) -> list[str]:
    """The dates (YYYY-MM-DD, soonest first) Yahoo lists for the next earnings report of `symbol`; [] when it lists none."""
    calendar = _call(symbol, lambda: _yf().Ticker(symbol).calendar)
    dates = calendar.get("Earnings Date") if isinstance(calendar, dict) else None
    return sorted({d.isoformat()[:10] if hasattr(d, "isoformat") else str(d)[:10] for d in (dates or [])})


def quotes(symbols: list[str]) -> dict[str, dict]:
    """Yahoo's market value, currency and last price for each symbol it answers for."""
    out = {}
    for s in symbols:
        info = _call(s, lambda s=s: _yf().Ticker(s).fast_info, archive_kind='quote')
        try:
            received_cap, received_last = info["market_cap"], info["last_price"]
            received_currency = info["currency"]
            cap, last = _num(received_cap), _num(received_last)
            out[s] = {"symbol": s, "marketCap": cap if cap is not None and math.isfinite(cap) and cap > 0 else None,
                      "currency": received_currency,
                      "regularMarketPrice": last if last is not None and math.isfinite(last) and last > 0 else None}
        except (KeyError, TypeError) as exc:
            source_inputs.yahoo_error(s, 'quote', exc)
            continue
        except Exception as exc:
            source_inputs.yahoo_error(s, 'quote', exc)
            raise
        source_inputs.yahoo_quote(s, {'market_cap': received_cap, 'last_price': received_last,
                                     'currency': received_currency}, out[s])
    return out


def market_values(symbols: list[str]) -> dict[str, float | None]:
    """Yahoo's ready-made market value in USD; None when Yahoo has none or does not answer (the price line then stays
    `not_computed` — roadmap section 3, "Valuation")."""
    try:
        got = quotes(symbols)
    except YahooError:
        return {s: None for s in symbols}
    out = {}
    for s in symbols:
        r = got.get(s) or {}
        mc, cur = r.get("marketCap"), r.get("currency")
        out[s] = float(mc) if mc and cur == "USD" else None
    return out
