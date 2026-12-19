"""Handoff: entry ticket, contract symbol (OCC/Schwab form; nio dropped TradingView links 2026-12-19), overnight leg; M0: contracts and open-point settings."""
import dataclasses
import unittest
from decimal import Decimal as D

from archie_rules import QUESTIONS, Settings, decide, entry
from archie_rules.contracts import OpenClose, Order, OrderMode, OrderType, OvernightDirection as OD, Side
from archie_rules.overnight import overnight_signal
from archie_rules.proposal import entry_proposals, occ_symbol
from archie_rules.contracts import Right
from verify.vhelpers import DAY, candle_index as ci, et, session, quote
from datetime import date


def signal():
    spec = {ci(9, 39): {"spy_open": "702.10", "spy_close": "702.40", "qqq": "512.60"}}
    return entry(decide(session(spec, base=("702.10", "15", "512.60"), spy_prior="700", qqq_prior="510")))


class Tickets(unittest.TestCase):
    def test_occ_symbol_format(self):
        self.assertEqual(occ_symbol("SPY", date(2026, 12, 15), Right.CALL, D("702")), "SPY   261215C00702000")
        self.assertEqual(occ_symbol("QQQ", date(2026, 12, 15), Right.PUT, D("513")), "QQQ   261215P00513000")

    def test_entry_proposals(self):
        # "Entry: BUY 2 LIMIT at the live ask, then SELL 2 STOP-LIMIT, stop at 50% of entry, limit at 45%"
        s = signal()
        q = {"SPY": quote("SPY   261215C00702000", "2.40"), "QQQ": quote("QQQ   261215C00513000", "3.00")}
        ps = entry_proposals(s, q, {})
        self.assertEqual([p.ticker for p in ps], ["SPY", "QQQ"])
        spy, qqq = ps
        leg = spy.legs[0]
        self.assertEqual((leg.side, leg.open_close, leg.quantity, leg.order_type, leg.limit),
                         (Side.BUY, OpenClose.OPEN, 2, OrderType.LIMIT, D("2.40")))
        self.assertEqual(leg.symbol, "SPY   261215C00702000")
        self.assertEqual((spy.protective_stop.quantity, spy.protective_stop.stop, spy.protective_stop.limit),
                         (2, D("1.20"), D("1.08")))
        self.assertEqual(qqq.legs[0].symbol, "QQQ   261215C00513000")
        self.assertEqual((qqq.protective_stop.stop, qqq.protective_stop.limit), (D("1.50"), D("1.35")))

    def test_ask_used_not_bid(self):
        from archie_rules.contracts import OptionQuote
        s = signal()
        q = {"SPY": OptionQuote("SPY   261215C00702000", D("2.30"), D("2.40"), et(9, 39)),
             "QQQ": OptionQuote("QQQ   261215C00513000", D("2.90"), D("3.00"), et(9, 39))}
        self.assertEqual(entry_proposals(s, q, {})[0].legs[0].limit, D("2.40"))


class Contracts(unittest.TestCase):
    def test_order_needs_approval(self):
        kw = dict(order_id="o1", proposal_id="p1", mode=OrderMode.PREFLIGHT, symbol="SPY", side=Side.BUY,
                  open_close=OpenClose.OPEN, quantity=2, order_type=OrderType.LIMIT, limit=D("1"), stop=None)
        with self.assertRaises(TypeError):
            Order(**kw)
        for bad in ("", None):
            with self.assertRaises((ValueError, TypeError)):
                Order(approval_id=bad, **kw)
        self.assertEqual(Order(approval_id="a1", **kw).approval_id, "a1")

    def test_frozen(self):
        s = signal()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            s.bias = None


class Overnight(unittest.TestCase):
    # "if SVX9 > SVX30 -> LONG; otherwise SHORT if the 30-day 25-delta risk reversal rose vs the
    #  prior close, LONG if it fell."
    def test_rule(self):
        o = lambda a, b, r, p: overnight_signal(D(a), D(b), D(r), D(p))
        self.assertIs(o("20.01", "20", "1", "2"), OD.LONG)     # just above -> LONG even if RR rose? (RR fell here)
        self.assertIs(o("20.01", "20", "2", "1"), OD.LONG)     # SVX9 > SVX30 wins over RR rise
        self.assertIs(o("20", "20", "2", "1"), OD.SHORT)       # at: not greater -> RR rule
        self.assertIs(o("20", "20", "1", "2"), OD.LONG)
        self.assertIs(o("19.99", "20", "-0.5", "-0.6"), OD.SHORT)
        self.assertIs(o("19.99", "20", "-0.6", "-0.5"), OD.LONG)

    def test_unchanged_rr_is_setting(self):
        for v in ("LONG", "SHORT", "NO_POSITION"):
            self.assertEqual(overnight_signal(D(1), D(2), D(1), D(1), Settings(overnight_rr_unchanged=v)).value, v)


class OpenPoints(unittest.TestCase):
    NEEDED = {
        "window_membership", "late_check", "candle_direction", "strike_rounding", "premium_basis",
        "ticket_price_rounding", "wall_reference", "wall_trigger", "runner_exit_time", "overnight_rr_unchanged",
    }

    def test_every_open_point_is_an_unconfirmed_setting(self):
        names = {f.name for f in dataclasses.fields(Settings)} - {"confirmed"}
        self.assertTrue(self.NEEDED <= names, self.NEEDED - names)
        self.assertTrue(self.NEEDED <= set(QUESTIONS))
        snap = Settings().snapshot()
        for n in self.NEEDED:
            self.assertIs(snap[n]["confirmed"], False, n)
        self.assertFalse(Settings().all_confirmed)

    def test_recorded_on_every_signal(self):
        sigs = decide(session())
        self.assertTrue(sigs)
        for s in sigs:
            self.assertTrue(self.NEEDED <= set(s.settings))


if __name__ == "__main__":
    unittest.main()
