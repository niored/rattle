"""Handoff: Bias rule, watch windows, 14:00 cutoff, candle anchoring."""
import unittest
from datetime import timedelta
from decimal import Decimal as D

from archie_rules import Settings, bias, three_minute_candles, window_for
from archie_rules.contracts import Bias, Candle, Window
from verify.vhelpers import DAY, et, session

BULL, BEAR, MIXED = Bias.BULLISH, Bias.BEARISH, Bias.MIXED


class BiasRule(unittest.TestCase):
    # "BULLISH (calls) = VIX below the Architect VIX pivot AND SPY and QQQ both green vs prior close.
    #  BEARISH (puts) = VIX at or above the pivot AND SPY and QQQ both red. Anything else = MIXED"
    def b(self, vix, spy="101", qqq="201", pivot="16"):
        return bias(D(vix), D(pivot), D(spy), D("100"), D(qqq), D("200"))

    def test_vix_just_below_pivot_both_green_bullish(self):
        self.assertIs(self.b("15.99"), BULL)

    def test_vix_at_pivot_both_green_is_mixed(self):
        self.assertIs(self.b("16"), MIXED)

    def test_vix_just_above_pivot_both_green_is_mixed(self):
        self.assertIs(self.b("16.01"), MIXED)

    def test_vix_at_pivot_both_red_bearish(self):
        self.assertIs(self.b("16", spy="99", qqq="199"), BEAR)

    def test_vix_just_above_pivot_both_red_bearish(self):
        self.assertIs(self.b("16.01", spy="99", qqq="199"), BEAR)

    def test_vix_just_below_pivot_both_red_mixed(self):
        self.assertIs(self.b("15.99", spy="99", qqq="199"), MIXED)

    def test_split_tickers_mixed(self):
        self.assertIs(self.b("15", spy="101", qqq="199"), MIXED)
        self.assertIs(self.b("17", spy="99", qqq="201"), MIXED)

    def test_unchanged_is_neither_green_nor_red(self):
        self.assertIs(self.b("15", spy="100", qqq="201"), MIXED)
        self.assertIs(self.b("17", spy="99", qqq="200"), MIXED)


def candle(h, m):
    start = et(h, m)
    return Candle(start, start + timedelta(minutes=3), D(1), D(1), D(1), D(1))


class Candles(unittest.TestCase):
    # "First completed 3-minute SPY candle (anchored at 9:30)"
    def test_anchored_at_930(self):
        cs = three_minute_candles(session().bars, "SPY", DAY)
        self.assertEqual(cs[0].start, et(9, 30))
        self.assertEqual(cs[0].end, et(9, 33))
        self.assertEqual(cs[1].start, et(9, 33))
        for c in cs:
            self.assertEqual((c.start - et(9, 30)).total_seconds() % 180, 0)

    def test_ohlc_from_minutes(self):
        s = session({0: {"spy_open": "101", "spy_close": "102"}})
        c = three_minute_candles(s.bars, "SPY", DAY)[0]
        self.assertEqual((c.open, c.close), (D("101"), D("102")))

    def test_incomplete_candle_not_completed(self):
        s = session()
        bars = tuple(b for b in s.bars if not (b.symbol == "SPY" and b.start == et(9, 35)))
        cs = three_minute_candles(bars, "SPY", DAY)
        self.assertNotIn(et(9, 33), [c.start for c in cs])


class Windows(unittest.TestCase):
    # "Watch windows (ET) 9:30-9:49, 9:50-10:19, 10:20-10:50, 10:59-11:30, one check at 13:59.
    #  No new entries at or after 14:00"
    def both(self):
        return (Settings(), Settings(window_membership="start_inside"))

    def test_candles_wholly_inside_each_window(self):
        cases = [((9, 30), Window.W1), ((9, 45), Window.W1), ((9, 51), Window.W2), ((10, 15), Window.W2),
                 ((10, 21), Window.W3), ((10, 45), Window.W3), ((11, 0), Window.W4), ((11, 24), Window.W4)]
        for st in self.both():
            for (h, m), w in cases:
                with self.subTest(start=(h, m), membership=st.window_membership):
                    self.assertIs(window_for(candle(h, m), DAY, st), w)

    def test_gaps_between_windows_not_judged(self):
        for st in self.both():
            for h, m in [(10, 51), (10, 54), (11, 33), (12, 0), (13, 0), (13, 48)]:
                with self.subTest(start=(h, m), membership=st.window_membership):
                    self.assertIsNone(window_for(candle(h, m), DAY, st))

    def test_late_check_candle(self):
        # last 3-min candle completed by 13:59 is 13:54-13:57
        self.assertIs(window_for(candle(13, 54), DAY), Window.LATE_CHECK)

    def test_1400_cutoff(self):
        # just below (ends 13:57) judged; at (ends 14:00) and above (ends 14:03) not
        for st in self.both():
            self.assertIsNotNone(window_for(candle(13, 54), DAY, st))
            self.assertIsNone(window_for(candle(13, 57), DAY, st))
            self.assertIsNone(window_for(candle(14, 0), DAY, st))


if __name__ == "__main__":
    unittest.main()
