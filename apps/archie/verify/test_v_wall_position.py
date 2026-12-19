"""Handoff: C1 gamma wall, +40%, runner, stop, and the stop-limit ticket prices."""
import unittest
from decimal import Decimal as D

from archie_rules import c1_wall
from archie_rules.contracts import Bias, GammaLevel, GammaSnapshot, OrderType, ProposalKind
from archie_rules.position import Action, Status, Tick, open_position, step
from verify.vhelpers import et, quote

BULL, BEAR = Bias.BULLISH, Bias.BEARISH


def snap(*levels):
    return GammaSnapshot("SPY", et(9, 50), tuple(GammaLevel(D(k), D(v)) for k, v in levels))


class Wall(unittest.TestCase):
    # "first significant positive Skylit gamma wall in the trade direction (>=0.25% away;
    #  significant = >=10% of the largest value within 2%)"
    P = D("100")

    def test_distance_bullish(self):
        ref = ("101", "1000")
        self.assertEqual(c1_wall(snap(("100.24", "1000"), ref), self.P, BULL), D("101"))   # just below 0.25%
        self.assertEqual(c1_wall(snap(("100.25", "1000"), ref), self.P, BULL), D("100.25"))  # at
        self.assertEqual(c1_wall(snap(("100.26", "1000"), ref), self.P, BULL), D("100.26"))  # above

    def test_distance_bearish(self):
        ref = ("99", "1000")
        self.assertEqual(c1_wall(snap(("99.76", "1000"), ref), self.P, BEAR), D("99"))
        self.assertEqual(c1_wall(snap(("99.75", "1000"), ref), self.P, BEAR), D("99.75"))
        self.assertEqual(c1_wall(snap(("99.74", "1000"), ref), self.P, BEAR), D("99.74"))

    def test_significance_10pct(self):
        big = ("101", "1000")
        self.assertEqual(c1_wall(snap(("100.5", "99.99"), big), self.P, BULL), D("101"))   # below 10%
        self.assertEqual(c1_wall(snap(("100.5", "100"), big), self.P, BULL), D("100.5"))   # at 10%
        self.assertEqual(c1_wall(snap(("100.5", "100.01"), big), self.P, BULL), D("100.5"))

    def test_reference_band_2pct(self):
        base = [("100.5", "150"), ("101", "1000")]
        # largest value just outside 2% does not set the reference
        self.assertEqual(c1_wall(snap(*base, ("102.01", "10000")), self.P, BULL), D("100.5"))
        # at exactly 2% and just inside, it does (threshold 1000 -> 100.5 not significant)
        self.assertEqual(c1_wall(snap(*base, ("102", "10000")), self.P, BULL), D("101"))
        self.assertEqual(c1_wall(snap(*base, ("101.99", "10000")), self.P, BULL), D("101"))
        # band is both sides of price
        self.assertEqual(c1_wall(snap(*base, ("98", "10000")), self.P, BULL), D("101"))
        self.assertEqual(c1_wall(snap(*base, ("97.99", "10000")), self.P, BULL), D("100.5"))

    def test_only_positive_walls_in_direction_first_one(self):
        s = snap(("99", "5000"), ("100.5", "-5000"), ("100.8", "500"), ("101.5", "1000"))
        self.assertEqual(c1_wall(s, self.P, BULL), D("100.8"))
        self.assertEqual(c1_wall(s, self.P, BEAR), D("99"))

    def test_no_wall(self):
        self.assertIsNone(c1_wall(snap(("99", "1000")), self.P, BULL))
        self.assertIsNone(c1_wall(None, self.P, BULL))


def ticks(state, seq):
    out = []
    for at, und, prem in seq:
        state, ins = step(state, Tick(at, D(und), quote("X", prem, at)))
        out.append(ins)
    return state, out


class Position(unittest.TestCase):
    def open(self, direction=BULL, entry="2.00", wall="101"):
        return open_position("SPY", "X", direction, D(entry), et(9, 40), D(wall) if wall else None)[0]

    def test_entry_protective_stop_ticket(self):
        # "SELL 2 STOP-LIMIT, stop at 50% of entry, limit at 45%"
        st, ins = open_position("SPY", "X", BULL, D("2.00"), et(9, 40), D("101"))
        self.assertEqual(len(ins), 1)
        i = ins[0]
        self.assertEqual((i.action, i.quantity, i.order_type), (Action.SELL, 2, OrderType.STOP_LIMIT))
        self.assertEqual((i.stop, i.limit), (D("1.00"), D("0.90")))
        self.assertEqual(st.open_quantity, 2)

    def test_ticket_prices_other_entries(self):
        for e, s, l in [("3.40", "1.70", "1.53"), ("1.00", "0.50", "0.45"), ("0.20", "0.10", "0.09")]:
            i = open_position("SPY", "X", BULL, D(e), et(9, 40), None)[1][0]
            self.assertEqual((i.stop, i.limit), (D(s), D(l)), e)

    def test_ticket_prices_off_tick_round_to_cent(self):
        i = open_position("SPY", "X", BULL, D("1.23"), et(9, 40), None)[1][0]
        self.assertIn(i.stop, (D("0.61"), D("0.62")))   # 0.615
        self.assertIn(i.limit, (D("0.55"), D("0.56")))  # 0.5535
        self.assertEqual(i.stop.as_tuple().exponent, -2)
        self.assertLess(i.limit, i.stop)

    def test_plus40_thresholds(self):
        for prem, hit in [("2.79", False), ("2.80", True), ("2.81", True)]:
            st, (ins,) = ticks(self.open(wall=None), [(et(10, 0), "100.5", prem)])
            self.assertEqual(st.open_quantity, 1 if hit else 2, prem)
            if hit:
                self.assertEqual(st.c1_reason, "PREMIUM_40")

    def test_c1_tickets(self):
        # "At C1: cancel the 2-lot stop, SELL 1 LIMIT, re-place a 1-lot stop-limit for the runner"
        st, (ins,) = ticks(self.open(wall=None), [(et(10, 0), "100.5", "2.80")])
        kinds = [(i.action, i.quantity, i.order_type) for i in ins]
        self.assertEqual(kinds, [(Action.CANCEL, 2, OrderType.STOP_LIMIT), (Action.SELL, 1, OrderType.LIMIT),
                                 (Action.SELL, 1, OrderType.STOP_LIMIT)])
        self.assertEqual((ins[2].stop, ins[2].limit), (D("1.00"), D("0.90")))
        self.assertTrue(all(i.kind is ProposalKind.C1_SELL for i in ins))

    def test_stop_thresholds_before_c1(self):
        # "Premium at or below 50% of entry: everything still open is closed"
        for prem, hit in [("1.01", False), ("1.00", True), ("0.99", True)]:
            st, (ins,) = ticks(self.open(), [(et(10, 0), "100.2", prem)])
            if hit:
                self.assertIs(st.status, Status.CLOSED, prem)
                self.assertEqual(st.open_quantity, 0)
                self.assertEqual(ins[0].quantity, 2)
                self.assertEqual(st.exit_reason, "STOP")
            else:
                self.assertIs(st.status, Status.OPEN, prem)
                self.assertEqual(ins, ())

    def test_wall_before_40(self):
        st, out = ticks(self.open(), [(et(9, 45), "100.5", "2.10"), (et(9, 50), "101.05", "2.50"),
                                      (et(10, 0), "101.5", "2.90")])
        self.assertEqual(out[0], ())
        self.assertEqual(st.c1_reason, "WALL")
        self.assertEqual(len(out[1]), 3)
        self.assertEqual(out[2], ())  # +40% later does not sell again
        self.assertEqual(st.open_quantity, 1)

    def test_40_before_wall(self):
        st, out = ticks(self.open(), [(et(9, 45), "100.5", "2.80"), (et(9, 50), "101.5", "3.00")])
        self.assertEqual(st.c1_reason, "PREMIUM_40")
        self.assertEqual(out[1], ())
        self.assertEqual(st.open_quantity, 1)

    def test_wall_bearish_direction(self):
        st, out = ticks(self.open(BEAR, wall="99"), [(et(9, 45), "99.5", "2.2"), (et(9, 50), "98.9", "2.3")])
        self.assertEqual(out[0], ())
        self.assertEqual(st.c1_reason, "WALL")
        # a bullish-side move does not trigger a bearish wall
        st2, out2 = ticks(self.open(BEAR, wall="99"), [(et(9, 45), "101.5", "2.2")])
        self.assertEqual(st2.open_quantity, 2)

    def test_stop_after_c1_on_runner(self):
        st, out = ticks(self.open(wall=None), [(et(9, 45), "100.5", "2.80"), (et(11, 0), "99", "1.00")])
        self.assertIs(st.status, Status.CLOSED)
        self.assertEqual(out[1][0].quantity, 1)
        self.assertEqual(st.exit_reason, "STOP")

    def test_runner_held_through_day(self):
        st, out = ticks(self.open(wall=None), [(et(9, 45), "100.5", "2.80"), (et(12, 0), "100.2", "1.50"),
                                               (et(15, 0), "100.2", "3.50")])
        self.assertEqual(out[1:], [(), ()])
        self.assertEqual(st.open_quantity, 1)
        self.assertIs(st.status, Status.OPEN)

    def test_runner_closed_before_close(self):
        st, out = ticks(self.open(wall=None), [(et(9, 45), "100.5", "2.80"), (et(15, 59), "100.2", "3.00")])
        self.assertIs(st.status, Status.CLOSED)
        self.assertEqual(st.exit_reason, "CLOSE")

    def test_closed_position_ignores_ticks(self):
        st, out = ticks(self.open(), [(et(9, 45), "100", "1.0"), (et(9, 50), "102", "5.0")])
        self.assertEqual(out[1], ())


if __name__ == "__main__":
    unittest.main()
