import unittest
from datetime import timedelta

from archie_rules.contracts import Candle, Window
from archie_rules.rules import three_minute_candles, window_for
from archie_rules.settings import Settings
from tests.helpers import DAY, D, bars, et


def candle_ending(hh, mm):
    end = et(hh, mm)
    return Candle(end - timedelta(minutes=3), end, D(1), D(1), D(1), D(1))


class Candles(unittest.TestCase):
    """Handoff: 'First completed 3-minute SPY candle (anchored at 9:30)'."""

    def test_anchored_at_930_with_ohlc_from_its_three_bars(self):
        cs = three_minute_candles(bars("SPY", [700, 702, 699, 701, 703, 704]), "SPY", DAY)
        self.assertEqual([c.start for c in cs], [et(9, 30), et(9, 33)])
        self.assertEqual([c.end for c in cs], [et(9, 33), et(9, 36)])
        first = cs[0]
        self.assertEqual((first.open, first.high, first.low, first.close), (D(700), D(702), D(699), D(699)))

    def test_incomplete_candle_is_not_completed(self):
        bs = bars("SPY", [700, 701, 702, 703, 704, 705])
        del bs[4]
        cs = three_minute_candles(bs, "SPY", DAY)
        self.assertEqual([c.start for c in cs], [et(9, 30)])

    def test_premarket_bars_are_ignored(self):
        cs = three_minute_candles(bars("SPY", [1, 2, 3, 4, 5, 6], start=(9, 27)), "SPY", DAY)
        self.assertEqual([c.start for c in cs], [et(9, 30)])

    def test_other_symbols_are_ignored(self):
        self.assertEqual(three_minute_candles(bars("QQQ", [1, 2, 3]), "SPY", DAY), ())


class Windows(unittest.TestCase):
    """Handoff: 'Watch windows (ET) 9:30-9:49, 9:50-10:19, 10:20-10:50, 10:59-11:30,
    one check at 13:59. No new entries at or after 14:00'."""

    def w(self, hh, mm, settings=Settings()):
        return window_for(candle_ending(hh, mm), DAY, settings)

    def test_windows_by_candle_close(self):
        cases = {
            (9, 33): Window.W1, (9, 48): Window.W1, (9, 51): Window.W2, (10, 18): Window.W2,
            (10, 21): Window.W3, (10, 48): Window.W3, (10, 51): None, (10, 57): None,
            (11, 0): Window.W4, (11, 30): Window.W4, (11, 33): None, (12, 0): None,
        }
        for (hh, mm), expected in cases.items():
            with self.subTest(close=f"{hh}:{mm:02d}"):
                self.assertIs(self.w(hh, mm), expected)

    def test_one_check_at_1359_judges_the_last_completed_candle(self):
        self.assertIs(self.w(13, 57), Window.LATE_CHECK)
        self.assertIsNone(self.w(13, 54))

    def test_no_new_entries_at_or_after_1400(self):
        self.assertIsNone(self.w(14, 0))
        self.assertIsNone(self.w(14, 3))

    def test_start_inside_setting_moves_boundary_candles(self):
        s = Settings(window_membership="start_inside")
        self.assertIs(self.w(9, 51, s), Window.W1)  # 9:48-9:51 starts in W1
        self.assertIs(self.w(11, 33, s), Window.W4)  # 11:30-11:33 starts in W4


if __name__ == "__main__":
    unittest.main()
