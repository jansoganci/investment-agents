"""The market value and the exchange rate behind the price line (Yahoo audit F-01 / F-02 / F-09; owner decision 2026-12-18).

One valuation day for everything: the latest completed session we have stored. The market value is that day's stored close
times the company's own share count (SEC cover page, all classes), checked against Yahoo's share count. Yahoo's ready-made
market cap is undated, so it is never taken as that day's value. The exchange rate is the latest valid one on or before the
valuation day and at most 4 days older. When a piece cannot be shown to belong together, the price stays and the ratios stay
empty with a short reason code (the cards and Decision Desk turn the code into words).
"""
from __future__ import annotations

from datetime import date
from math import isfinite

from shared import config, prices
from shared.prices import corrections

MAX_FX_AGE = 4        # calendar days
MAX_PRICE_AGE = 7     # a stored close older than this is not a current valuation
MAX_SHARES_AGE = 400  # days between the share count's date and the valuation day (a 20-F count is a year old)
SHARES_AGREE = 0.05   # the SEC count and Yahoo's implied count may differ by 5 %

REASONS = {
    "no_price": "no stored closing price",
    "non_usd_price": "the stored price is not in US dollars",
    "stale_price": "the stored closing price is older than 7 days",
    "no_shares": "no share count in the company's filings",
    "shares_stale": "the filed share count is more than 400 days older than the price",
    "adr_ratio_unverified": "the ADR ratio is not confirmed (settings adr_ratios)",
    "shares_after_price": "every filed share count is dated after the price day, so none belongs to it",
    "shares_before_split": "a share split came after the filed share count's date; the count's scale is not verified",
    "price_currency_unknown": "the stored price has no currency, so it is not treated as US dollars",
    "fx_currency_unknown": "the stored exchange rate has no currency, so its direction is unknown",
    "shares_mismatch": "the filed share count and Yahoo's share count differ by more than 5%",
    "no_fx": "no exchange rate on or before the valuation day",
    "fx_stale": "the latest exchange rate is more than 4 days older than the valuation day",
    "fx_invalid": "the stored exchange rate is not a usable number",
    "market_value_invalid": "the market value is not a usable number",
    "fx_direction": "the stored exchange rate is not quoted in US dollars",
    "no_annual_figures": "no annual figures",
    "fcf_latest_missing": "operating cash, capital spending or stock compensation is missing for the latest period",
    "fcf_ttm_incomplete": "the last-4-quarters free cash flow is incomplete; the latest fiscal year is used",
    "fcf_window_incomplete": "three consecutive fiscal years of free cash flow are not all available",
}


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def fx_for(conn, currency: str | None, valuation_day: str | None):
    """(rate to USD, its date, reason). USD needs no rate."""
    sym = prices.fx_symbol(currency)
    if sym is None:
        return 1.0, valuation_day, None
    if not valuation_day:
        return None, None, "no_fx"
    row = conn.execute("SELECT date, close, currency FROM prices_effective WHERE symbol = ? AND date <= ? "
                       "AND close IS NOT NULL ORDER BY date DESC LIMIT 1", (sym, valuation_day)).fetchone()
    if not row:
        return None, None, "no_fx"
    day, close, quoted = row
    if close is None or not isfinite(close) or close <= 0:
        return None, None, "fx_invalid"
    if quoted is None:
        return None, None, "fx_currency_unknown"
    if quoted != "USD":
        return None, None, "fx_direction"
    if _days(day, valuation_day) > MAX_FX_AGE:
        return None, day, "fx_stale"
    return close, day, None


def market_value(conn, ticker: str, facts, last, quote, today: str):
    """(market value in USD, shares used or None, the share count's own date, [reason codes])."""
    if not last:
        return None, None, None, ["no_price"]
    day, close = last
    cur = conn.execute("SELECT currency FROM prices WHERE symbol = ? AND date = ?", (ticker, day)).fetchone()
    if not cur or cur[0] is None:
        return None, None, None, ["price_currency_unknown"]
    if cur[0] != "USD":
        return None, None, None, ["non_usd_price"]
    if _days(day, today) > MAX_PRICE_AGE:
        return None, None, None, ["stale_price"]
    shares = facts.outstanding_shares(not_after=day)  # a count dated after the price day does not belong to that price
    if not shares:
        if facts.outstanding_shares():
            return None, None, None, ["shares_after_price"]
        return None, None, None, ["no_shares"]
    # a real split between the count's date and the price day: the stored price is on the new scale, the count may not be
    # (a distribution of another company's shares does not change the count and is ignored)
    events = [(d, r) for d, r in corrections.effective_splits(conn, ticker, with_distributions=True)
              if shares["as_of"] < d <= day]
    if events and any(c != "distribution" for c in facts.classify_events(events).values()):
        return None, None, shares["as_of"], ["shares_before_split"]
    if _days(shares["as_of"], day) > MAX_SHARES_AGE:
        return None, None, shares["as_of"], ["shares_stale"]
    count = shares["value"]
    if facts.foreign_issuer:
        ratio = (config.settings().get("adr_ratios") or {}).get(ticker.upper())
        if not ratio or ratio <= 0:
            return None, None, shares["as_of"], ["adr_ratio_unverified"]
        count = count / ratio  # ordinary shares ÷ (ordinary shares per ADS) = ADS
    if quote:
        cap, last_price = quote.get("marketCap"), quote.get("regularMarketPrice")
        if cap and last_price and quote.get("currency") == "USD" and last_price > 0:
            implied = cap / last_price
            if abs(implied / count - 1) > SHARES_AGREE:
                return None, None, shares["as_of"], ["shares_mismatch"]
    return close * count, count, shares["as_of"], []
