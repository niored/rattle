import unittest
from dataclasses import replace
from datetime import date, timedelta

from archie_rules.contracts import Bias, CalendarEvent, Decision, Reason, Right, Window
from archie_rules.rules import decide, entry
from archie_rules.serialize import canonical_json
from archie_rules.settings import QUESTIONS, Settings
from tests.helpers import DAY, D, et, flat, minutes_until, session

N = minutes_until(16, 0)


def rising(start, step="0.1", n=N):
    return [D(str(start)) + D(step) * i for i in range(n)]


def falling(start, step="0.1", n=N):
    return [D(str(start)) - D(step) * i for i in range(n)]


def by_close(signals):
    return {(s.evaluated_at): s for s in signals}


class Entry(unittest.TestCase):
    """Handoff: 'One trade a day, both tickers, entered on a confirming 3-minute SPY
    candle while the VIX bias holds' and 'First completed 3-minute SPY candle
    (anchored at 9:30) that closes in the trade direction while the bias still holds
    at its close'."""

    def test_first_confirming_candle_enters_both_tickers(self):
        sigs = decide(session(rising(701), flat(601, N), flat(19, N)))
        first = sigs[0]
        self.assertEqual(first.evaluated_at, et(9, 33))
        self.assertIs(first.decision, Decision.ENTER)
        self.assertIs(first.bias, Bias.BULLISH)
        self.assertEqual([l.ticker for l in first.legs], ["SPY", "QQQ"])
        self.assertTrue(all(l.right is Right.CALL and l.expiry == DAY for l in first.legs))

    def test_one_trade_a_day(self):
        sigs = decide(session(rising(701), flat(601, N), flat(19, N)))
        self.assertEqual(sum(s.decision is Decision.ENTER for s in sigs), 1)
        self.assertTrue(all(s.reason is Reason.ALREADY_TRADED for s in sigs[1:]))

    def test_bias_must_hold_at_the_candle_close(self):
        qqq = flat(599, 3) + flat(601, N - 3)  # red at the 9:33 close, green after
        sigs = decide(session(rising(701), qqq, flat(19, N)))
        self.assertIs(sigs[0].reason, Reason.MIXED_BIAS)
        self.assertIs(sigs[1].decision, Decision.ENTER)
        self.assertEqual(sigs[1].evaluated_at, et(9, 36))

    def test_candle_against_the_bias_does_not_enter(self):
        spy = [D("702"), D("701.5"), D("701")] + rising("701.1", n=N - 3)
        sigs = decide(session(spy, flat(601, N), flat(19, N)))
        self.assertIs(sigs[0].reason, Reason.CANDLE_AGAINST_BIAS)
        self.assertIs(sigs[1].decision, Decision.ENTER)

    def test_bearish_day_buys_puts(self):
        sigs = decide(session(falling(699), flat(599, N), flat(21, N)))
        self.assertIs(entry(sigs).bias, Bias.BEARISH)
        self.assertTrue(all(l.right is Right.PUT for l in entry(sigs).legs))

    def test_mixed_day_never_trades(self):
        sigs = decide(session(rising(701), flat(599, N), flat(19, N)))
        self.assertIsNone(entry(sigs))
        self.assertTrue(all(s.reason is Reason.MIXED_BIAS for s in sigs))

    def test_only_judged_candles_produce_signals(self):
        sigs = decide(session(rising(701), flat(599, N), flat(19, N)))
        windows = [s.window for s in sigs]
        # W1: 9:33..9:48 (6), W2: 9:51..10:18 (10), W3: 10:21..10:48 (10),
        # W4: 11:00..11:30 (11), late check 13:57 (1)
        self.assertEqual(len(sigs), 38)
        self.assertEqual(windows[-1], Window.LATE_CHECK)
        self.assertTrue(all(s.evaluated_at < et(14, 0) for s in sigs))


class Strike(unittest.TestCase):
    """Handoff: 'strike = price at entry rounded to $1, same signal and time'."""

    def test_each_ticker_uses_its_own_price_at_the_signal(self):
        spy = [D("701.6"), D("702.0"), D("702.4")] + rising("702.5", n=N - 3)
        qqq = [D("601.4")] * N
        legs = entry(decide(session(spy, qqq, flat(19, N)))).legs
        self.assertEqual((legs[0].underlying_price, legs[0].strike), (D("702.4"), D("702")))
        self.assertEqual((legs[1].underlying_price, legs[1].strike), (D("601.4"), D("601")))

    def test_half_dollar_follows_the_rounding_setting(self):
        spy = [D("701.6"), D("702.0"), D("702.5")] + rising("702.6", n=N - 3)
        sig = entry(decide(session(spy, flat(601, N), flat(19, N))))
        self.assertEqual(sig.legs[0].strike, D("703"))
        sig = entry(decide(session(spy, flat(601, N), flat(19, N)), Settings(strike_rounding="ROUND_HALF_EVEN")))
        self.assertEqual(sig.legs[0].strike, D("702"))


class NewsBlackout(unittest.TestCase):
    """Handoff: 'No entry 15 min either side of a high-impact US release; on FOMC days
    no entries from 13:45'."""

    def test_15_minutes_either_side_inclusive(self):
        cal = [CalendarEvent(et(9, 45), "CPI", high_impact=True)]
        sigs = decide(session(rising(701), flat(601, N), flat(19, N), calendar=cal))
        s = by_close(sigs)
        for hh, mm in [(9, 33), (9, 48), (9, 57), (10, 0)]:
            self.assertIs(s[et(hh, mm)].reason, Reason.NEWS_BLACKOUT)
        self.assertIs(s[et(10, 3)].decision, Decision.ENTER)

    def test_exclusive_edge_setting_lets_the_15_minute_candle_through(self):
        cal = [CalendarEvent(et(9, 45), "CPI", high_impact=True)]
        sigs = decide(session(rising(701), flat(601, N), flat(19, N), calendar=cal), Settings(blackout_edge="exclusive"))
        self.assertEqual(entry(sigs).evaluated_at, et(10, 0))

    def test_low_impact_release_does_not_block(self):
        cal = [CalendarEvent(et(9, 33), "Minor", high_impact=False)]
        self.assertEqual(entry(decide(session(rising(701), flat(601, N), flat(19, N), calendar=cal))).evaluated_at,
                         et(9, 33))

    def test_fomc_day_no_entries_from_1345(self):
        n = minutes_until(13, 57)
        spy = falling(710, n=n - 3) + rising(705, n=3)  # only the 13:54-13:57 candle is green
        # Press conference at 14:30 so the 15-minute blackout does not cover 13:57.
        cal = [CalendarEvent(et(14, 30), "FOMC press conference", high_impact=True, fomc=True)]
        plain = entry(decide(session(spy, flat(601, n), flat(19, n))))
        self.assertEqual((plain.window, plain.evaluated_at), (Window.LATE_CHECK, et(13, 57)))
        fomc = decide(session(spy, flat(601, n), flat(19, n), calendar=cal))
        self.assertIsNone(entry(fomc))
        self.assertIs(fomc[-1].reason, Reason.FOMC_CUTOFF)

    def test_fomc_day_morning_entries_still_allowed(self):
        cal = [CalendarEvent(et(14, 0), "FOMC statement", high_impact=True, fomc=True)]
        self.assertEqual(entry(decide(session(rising(701), flat(601, N), flat(19, N), calendar=cal))).evaluated_at,
                         et(9, 33))


class PlanAndData(unittest.TestCase):
    def test_missing_plan_blocks_entries(self):
        sigs = decide(session(rising(701), flat(601, N), flat(19, N), plan_date=None))
        self.assertTrue(all(s.reason is Reason.PLAN_MISSING for s in sigs))

    def test_stale_plan_blocks_entries(self):
        sigs = decide(session(rising(701), flat(601, N), flat(19, N), plan_date=date(2026, 12, 14)))
        self.assertTrue(all(s.reason is Reason.PLAN_STALE for s in sigs))

    def test_missing_vix_bar_at_the_close_is_missing_data(self):
        inputs = session(rising(701), flat(601, N), flat(19, N))
        dropped = tuple(b for b in inputs.bars if not (b.symbol == "VIX" and b.start == et(9, 32)))
        sigs = decide(replace(inputs, bars=dropped))
        self.assertIs(sigs[0].reason, Reason.MISSING_DATA)
        self.assertIs(sigs[1].decision, Decision.ENTER)


class Determinism(unittest.TestCase):
    def test_same_inputs_give_byte_identical_signals(self):
        inputs = session(rising(701), flat(601, N), flat(19, N))
        self.assertEqual(canonical_json(decide(inputs)), canonical_json(decide(inputs)))

    def test_input_order_of_bars_does_not_matter(self):
        inputs = session(rising(701), flat(601, N), flat(19, N))
        shuffled = replace(inputs, bars=tuple(reversed(inputs.bars)))
        a, b = decide(inputs), decide(shuffled)
        self.assertEqual([(s.evaluated_at, s.decision, s.reason) for s in a],
                         [(s.evaluated_at, s.decision, s.reason) for s in b])

    def test_settings_are_recorded_unconfirmed_with_their_question(self):
        sig = decide(session(rising(701), flat(601, N), flat(19, N)))[0]
        self.assertEqual(set(sig.settings), set(QUESTIONS))
        for name, rec in sig.settings.items():
            self.assertEqual(rec["question"], QUESTIONS[name][0])
            self.assertFalse(rec["confirmed"])

    def test_digest_changes_with_settings(self):
        inputs = session(rising(701), flat(601, N), flat(19, N))
        a = decide(inputs)[0].inputs_digest
        b = decide(inputs, Settings().confirm("premium_basis"))[0].inputs_digest
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
