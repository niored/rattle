"""Handoff: entry trigger, one trade a day, blackout, FOMC, strike, both tickers."""
import unittest
from decimal import Decimal as D

from archie_rules import decide, entry, strike
from archie_rules.contracts import Bias, Decision, Reason, Right, Window
from archie_rules.rules import after_fomc_cutoff, in_news_blackout
from archie_rules.settings import Settings
from verify.vhelpers import DAY, candle_index as ci, et, event, session

BULL_UP = {"spy_open": "101", "spy_close": "101.40", "qqq": "201.60"}


def enter(sigs):
    return [s for s in sigs if s.decision is Decision.ENTER]


class Trigger(unittest.TestCase):
    def test_bullish_first_confirming_candle_enters_calls(self):
        sigs = decide(session({ci(9, 39): BULL_UP, ci(9, 45): BULL_UP}))
        e = enter(sigs)
        self.assertEqual(len(e), 1)
        s = e[0]
        self.assertEqual(s.evaluated_at, et(9, 39))
        self.assertIs(s.bias, Bias.BULLISH)
        self.assertIs(s.window, Window.W1)
        self.assertEqual([l.ticker for l in s.legs], ["SPY", "QQQ"])
        self.assertTrue(all(l.right is Right.CALL for l in s.legs))
        self.assertTrue(all(l.expiry == DAY for l in s.legs))
        # strike = price at entry rounded to $1; QQQ with its own price
        self.assertEqual(s.legs[0].strike, D("101"))
        self.assertEqual(s.legs[1].strike, D("202"))
        # earlier non-confirming candles did not enter
        for x in sigs:
            if x.evaluated_at < et(9, 39):
                self.assertIs(x.decision, Decision.NO_ENTRY)

    def test_bearish_enters_puts(self):
        down = {"spy_open": "99", "spy_close": "98.70", "qqq": "197.30", "vix": "17"}
        s = entry(decide(session({ci(9, 51): down}, base=("99", "17", "199"))))
        self.assertIsNotNone(s)
        self.assertIs(s.bias, Bias.BEARISH)
        self.assertEqual(s.evaluated_at, et(9, 51))
        self.assertTrue(all(l.right is Right.PUT for l in s.legs))
        self.assertEqual((s.legs[0].strike, s.legs[1].strike), (D("99"), D("197")))

    def test_bearish_day_up_candle_does_not_enter(self):
        up = {"spy_open": "99", "spy_close": "99.30", "qqq": "199"}
        self.assertIsNone(entry(decide(session({ci(9, 39): up}, base=("99", "17", "199")))))

    def test_mixed_day_never_enters(self):
        # VIX below pivot but QQQ red -> MIXED
        spec = {i: BULL_UP | {"qqq": "199"} for i in range(0, 95)}
        sigs = decide(session(spec, base=("101", "15", "199")))
        self.assertEqual(enter(sigs), [])
        self.assertTrue(all(s.bias is Bias.MIXED for s in sigs))

    def test_bias_must_hold_at_candle_close(self):
        # candle closes up, but VIX at its close is at the pivot -> no bullish entry
        spec = {ci(9, 39): BULL_UP | {"vix": "16"}, ci(9, 51): BULL_UP}
        s = entry(decide(session(spec)))
        self.assertEqual(s.evaluated_at, et(9, 51))

    def test_qqq_green_needed_at_close(self):
        spec = {ci(9, 39): BULL_UP | {"qqq": "199.99"}, ci(9, 42): BULL_UP}
        self.assertEqual(entry(decide(session(spec))).evaluated_at, et(9, 42))

    def test_one_trade_a_day(self):
        spec = {i: BULL_UP for i in range(0, 95)}
        sigs = decide(session(spec))
        self.assertEqual(len(enter(sigs)), 1)
        self.assertEqual(enter(sigs)[0].evaluated_at, et(9, 33))
        self.assertEqual(len({s.session_date for s in sigs}), 1)
        self.assertTrue(all(s.reason is Reason.ALREADY_TRADED for s in sigs[1:]))

    def test_qqq_entered_on_spy_candle_same_time(self):
        # QQQ's own candle is flat/down; only the SPY candle matters, QQQ gets its own strike
        spec = {ci(10, 24): {"spy_open": "702.10", "spy_close": "702.40", "qqq": "512.60"}}
        s = entry(decide(session(spec, base=("702.10", "15", "512.60"), spy_prior="700", qqq_prior="510")))
        self.assertEqual(s.evaluated_at, et(10, 24))
        spy, qqq = s.legs
        self.assertEqual((spy.ticker, spy.strike, spy.underlying_price), ("SPY", D("702"), D("702.40")))
        self.assertEqual((qqq.ticker, qqq.strike, qqq.underlying_price), ("QQQ", D("513"), D("512.60")))

    def test_confirming_candle_outside_windows_ignored(self):
        spec = {ci(10, 54): BULL_UP, ci(10, 57): BULL_UP, ci(12, 0): BULL_UP, ci(11, 3): BULL_UP}
        self.assertEqual(entry(decide(session(spec))).evaluated_at, et(11, 3))

    def test_late_check_enters_and_nothing_at_or_after_1400(self):
        self.assertEqual(entry(decide(session({ci(13, 57): BULL_UP}))).evaluated_at, et(13, 57))
        self.assertIsNone(entry(decide(session({ci(14, 0): BULL_UP, ci(14, 3): BULL_UP}))))

    def test_signals_record_settings_all_unconfirmed(self):
        for s in decide(session({ci(9, 39): BULL_UP})):
            self.assertTrue(s.settings)
            self.assertTrue(all(v["confirmed"] is False for v in s.settings.values()))


class Blackout(unittest.TestCase):
    # "No entry 15 min either side of a high-impact US release"
    def test_function_thresholds(self):
        ev = [event(10, 0)]
        self.assertTrue(in_news_blackout(et(9, 46), ev))   # 14 min before
        self.assertTrue(in_news_blackout(et(10, 14), ev))  # 14 min after
        self.assertFalse(in_news_blackout(et(9, 44), ev))  # 16 min before
        self.assertFalse(in_news_blackout(et(10, 16), ev))  # 16 min after
        self.assertFalse(in_news_blackout(et(10, 5), [event(10, 0, high=False)]))

    def test_function_exactly_15(self):
        # boundary: "15 min either side" read as inclusive
        ev = [event(10, 0)]
        self.assertTrue(in_news_blackout(et(9, 45), ev))
        self.assertTrue(in_news_blackout(et(10, 15), ev))

    def test_decide_just_inside_and_outside(self):
        # candle ends 10:00; release 9:46 (14 min) blocks, 9:44 (16 min) does not
        spec = {ci(10, 0): BULL_UP}
        self.assertIsNone(entry(decide(session(spec, calendar=[event(9, 46)]))))
        self.assertEqual(entry(decide(session(spec, calendar=[event(9, 44)]))).evaluated_at, et(10, 0))
        self.assertIsNone(entry(decide(session(spec, calendar=[event(10, 14)]))))
        self.assertIsNotNone(entry(decide(session(spec, calendar=[event(10, 16)]))))

    def test_blackout_over_first_confirming_candle(self):
        # 8:30-style release moved to 9:40: first confirming candle (9:39) is blocked;
        # the next confirming candle outside the blackout (10:03, 23 min after) enters
        spec = {ci(9, 39): BULL_UP, ci(9, 51): BULL_UP, ci(10, 3): BULL_UP}
        sigs = decide(session(spec, calendar=[event(9, 40)]))
        blocked = [s for s in sigs if s.evaluated_at in (et(9, 39), et(9, 51))]
        self.assertTrue(all(s.decision is Decision.NO_ENTRY for s in blocked))
        self.assertTrue(all(s.reason is Reason.NEWS_BLACKOUT for s in blocked))
        self.assertEqual(entry(sigs).evaluated_at, et(10, 3))

    def test_low_impact_does_not_block(self):
        s = entry(decide(session({ci(9, 39): BULL_UP}, calendar=[event(9, 39, high=False)])))
        self.assertEqual(s.evaluated_at, et(9, 39))


class Fomc(unittest.TestCase):
    # "on FOMC days no entries from 13:45"
    def test_function_thresholds(self):
        ev = [event(14, 0, fomc=True, title="FOMC")]
        self.assertFalse(after_fomc_cutoff(et(13, 44), ev))
        self.assertTrue(after_fomc_cutoff(et(13, 45), ev))
        self.assertTrue(after_fomc_cutoff(et(13, 46), ev))
        self.assertFalse(after_fomc_cutoff(et(13, 46), [event(14, 0, title="CPI")]))

    def test_fomc_day_late_check_blocked(self):
        # FOMC statement at 14:30 (33 min after the 13:57 candle, so not the 15-min blackout)
        cal = [event(14, 30, fomc=True, title="FOMC")]
        sigs = decide(session({ci(13, 57): BULL_UP}, calendar=cal))
        self.assertIsNone(entry(sigs))
        late = [s for s in sigs if s.evaluated_at == et(13, 57)][0]
        self.assertIs(late.reason, Reason.FOMC_CUTOFF)

    def test_fomc_day_morning_entry_allowed(self):
        cal = [event(14, 0, fomc=True, title="FOMC")]
        self.assertEqual(entry(decide(session({ci(9, 39): BULL_UP}, calendar=cal))).evaluated_at, et(9, 39))

    def test_non_fomc_day_late_check_allowed(self):
        cal = [event(14, 30, title="Something")]
        self.assertIsNotNone(entry(decide(session({ci(13, 57): BULL_UP}, calendar=cal))))


class StrikeRounding(unittest.TestCase):
    # "strike = price at entry rounded to $1"
    def test_rounding(self):
        for p, k in [("702.49", "702"), ("702.51", "703"), ("702.00", "702"), ("701.99", "702"),
                     ("512.60", "513"), ("512.4", "512")]:
            self.assertEqual(strike(D(p)), D(k), p)

    def test_half_follows_setting(self):
        self.assertEqual(strike(D("702.50"), Settings(strike_rounding="ROUND_HALF_UP")), D("703"))
        self.assertEqual(strike(D("702.50"), Settings(strike_rounding="ROUND_HALF_DOWN")), D("702"))


if __name__ == "__main__":
    unittest.main()
