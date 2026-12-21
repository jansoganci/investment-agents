"""Regression for high-valued Yahoo market indexes and existing price guards (no network)."""
import unittest

from shared.prices import validate


DATES = ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18")
# The rows rejected in the 2026-12-21 nightly job (owner's read-only report).
INDEX_CLOSES = {
    "^GSPC": (6984.580078125, 6893.4599609375, 6974.080078125, 7196.60009765625, 7301.330078125),
    "^IXIC": (23308.75, 23106.4296875, 23448.5, 24420.1796875, 24888.1796875),
}


def parsed(dates, closes, currency="USD"):
    return {"rows": [(d, c, c) for d, c in zip(dates, closes)],
            "splits": [], "dividends": [], "currency": currency}


class TestIndexValidation(unittest.TestCase):
    def test_reported_index_rows_are_accepted(self):
        for symbol, closes in INDEX_CLOSES.items():
            with self.subTest(symbol=symbol):
                rows, divs, splits, rejects = validate.clean(symbol, parsed(DATES, closes), closes[0], "USD")
                self.assertEqual(rows, {d: (c, c) for d, c in zip(DATES, closes)})
                self.assertEqual((divs, splits, rejects), ({}, {}, []))
                self.assertEqual(validate.kind(symbol.lower()), "equity")
                self.assertFalse(validate.round_the_clock(symbol))

    def test_treasury_yields_keep_rate_bound(self):
        for symbol in ("^TNX", "^IRX", "^FVX", "^TYX"):
            with self.subTest(symbol=symbol):
                self.assertEqual(validate.kind(symbol.lower()), "rate")
                rows, _, _, rejects = validate.clean(symbol, parsed(DATES[:2], (4.25, 1001.0)))
                self.assertEqual(rows, {DATES[0]: (4.25, 4.25)})
                self.assertIn("not a plausible level", rejects[0])

    def test_other_index_levels_have_equity_guards(self):
        for symbol in ("^DJI", "^N225", "XU100.IS"):
            with self.subTest(symbol=symbol):
                self.assertEqual(validate.kind(symbol), "equity")
                rows, _, _, rejects = validate.clean(symbol, parsed(DATES[:2], (15000.0, 200000.0)))
                self.assertEqual(rows, {DATES[0]: (15000.0, 15000.0)})
                self.assertIn("more than 10x", rejects[0])

    def test_index_guards_do_not_allow_invalid_or_weekend_rows(self):
        payload = parsed((DATES[0], DATES[1], DATES[2], "2026-12-20"),
                         (8000.0, -1.0, float("nan"), 8100.0))
        rows, _, _, rejects = validate.clean("^GSPC", payload)
        self.assertEqual(rows, {DATES[0]: (8000.0, 8000.0)})
        self.assertEqual(len(rejects), 3)
        self.assertIn("weekend bar", rejects[-1])
        self.assertIn("currency changed", validate.clean("^GSPC", payload, known_currency="JPY")[3][0])
        conflicts = parsed((DATES[0], DATES[0]), (10000.0, 11000.0))
        self.assertEqual(validate.clean("^IXIC", conflicts)[0], {})
        self.assertIn("two bars", validate.clean("^IXIC", conflicts)[3][0])

    def test_fx_future_and_crypto_rules_are_unchanged(self):
        self.assertEqual(validate.kind("TRY=X"), "fx")
        self.assertEqual(validate.kind("GC=F"), "future")
        self.assertEqual(validate.kind("BTC-USD"), "crypto")
        self.assertIn("moved more than 25%", validate.clean("TRY=X", parsed(DATES[:2], (50.0, 70.0)))[3][0])
        sunday = parsed(("2026-12-20",), (3677.9,))
        self.assertEqual(validate.clean("GC=F", sunday)[0], {})
        self.assertIn("weekend bar", validate.clean("GC=F", sunday)[3][0])
        self.assertIn("2026-12-20", validate.clean("BTC-USD", sunday)[0])
