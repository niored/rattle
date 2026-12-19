import unittest

from archie_rules.contracts import Bias, OptionQuote, OrderType, ProposalKind
from archie_rules.position import Action, Status, Tick, entry_instruction, open_position, step
from tests.helpers import D, et

C = "SPY   261215C00702000"


def tick(hh, mm, underlying, bid, ask=None):
    bid = D(str(bid))
    return Tick(et(hh, mm), D(str(underlying)), OptionQuote(C, bid, D(str(ask)) if ask else bid + D("0.02"), et(hh, mm)))


def opened(fill="2.00", wall="705", direction=Bias.BULLISH):
    return open_position("SPY", C, direction, D(fill), et(9, 34), D(wall) if wall else None)


class EntryTickets(unittest.TestCase):
    """Handoff: 'Entry: BUY 2 LIMIT at the live ask, then SELL 2 STOP-LIMIT, stop at
    50% of entry, limit at 45%'."""

    def test_buy_2_limit_at_the_ask(self):
        i = entry_instruction(et(9, 33), D("2.10"))
        self.assertEqual((i.action, i.quantity, i.order_type, i.limit), (Action.BUY, 2, OrderType.LIMIT, D("2.10")))

    def test_protective_stop_after_fill(self):
        state, (stop,) = opened("2.35")
        self.assertEqual((stop.action, stop.quantity, stop.order_type), (Action.SELL, 2, OrderType.STOP_LIMIT))
        self.assertEqual((stop.stop, stop.limit), (D("1.18"), D("1.06")))  # 1.175 and 1.0575 to the cent
        self.assertEqual(state.open_quantity, 2)


class C1AndRunner(unittest.TestCase):
    """Handoff: C1 'at the first significant positive Skylit gamma wall ... or at +40%
    premium, whichever comes first'; C2 'Held to the close'; 'At C1: cancel the 2-lot
    stop, SELL 1 LIMIT, re-place a 1-lot stop-limit for the runner'."""

    def test_plus_40_percent_first(self):
        state, _ = opened()
        state, out = step(state, tick(9, 40, 702, "2.80"))
        self.assertEqual([(i.action, i.quantity, i.order_type) for i in out], [
            (Action.CANCEL, 2, OrderType.STOP_LIMIT), (Action.SELL, 1, OrderType.LIMIT),
            (Action.SELL, 1, OrderType.STOP_LIMIT)])
        self.assertEqual(out[1].limit, D("2.80"))
        self.assertEqual((state.open_quantity, state.c1_reason), (1, "PREMIUM_40"))

    def test_just_under_40_percent_holds(self):
        state, _ = opened()
        state, out = step(state, tick(9, 40, 702, "2.79"))
        self.assertEqual((out, state.open_quantity), ((), 2))

    def test_wall_first(self):
        state, _ = opened()
        state, out = step(state, tick(9, 40, "705.00", "2.30"))
        self.assertEqual((state.open_quantity, state.c1_reason), (1, "WALL"))
        self.assertEqual(out[2].stop, D("1.00"))

    def test_wall_for_puts_is_below(self):
        state, _ = opened(wall="695", direction=Bias.BEARISH)
        state, _ = step(state, tick(9, 40, "695.50", "2.10"))
        self.assertEqual(state.open_quantity, 2)
        state, _ = step(state, tick(9, 41, "695.00", "2.10"))
        self.assertEqual((state.open_quantity, state.c1_reason), (1, "WALL"))

    def test_c1_only_once(self):
        state, _ = opened()
        state, _ = step(state, tick(9, 40, 702, "2.80"))
        state, out = step(state, tick(9, 41, 706, "3.50"))
        self.assertEqual((out, state.open_quantity), ((), 1))

    def test_runner_held_to_the_close(self):
        state, _ = opened()
        state, _ = step(state, tick(9, 40, 702, "2.80"))
        state, out = step(state, tick(15, 54, 706, "4.00"))
        self.assertEqual((out, state.open_quantity), ((), 1))
        state, out = step(state, tick(15, 55, 706, "4.00"))
        self.assertEqual(out[-1].kind, ProposalKind.RUNNER_EXIT)
        self.assertEqual((out[-1].action, out[-1].quantity), (Action.SELL, 1))
        self.assertIs(state.status, Status.CLOSED)


class Stop(unittest.TestCase):
    """Handoff: 'Premium at or below 50% of entry: everything still open is closed'."""

    def test_exactly_50_percent_closes_both(self):
        state, _ = opened()
        state, (i,) = step(state, tick(9, 40, 699, "1.00"))
        self.assertEqual((i.kind, i.quantity), (ProposalKind.STOP_EXIT, 2))
        self.assertIs(state.status, Status.CLOSED)

    def test_just_above_50_percent_holds(self):
        state, _ = opened()
        state, out = step(state, tick(9, 40, 699, "1.01"))
        self.assertEqual((out, state.open_quantity), ((), 2))

    def test_stop_after_c1_closes_the_runner(self):
        state, _ = opened()
        state, _ = step(state, tick(9, 40, 702, "2.80"))
        state, (i,) = step(state, tick(10, 30, 699, "0.90"))
        self.assertEqual((i.kind, i.quantity), (ProposalKind.STOP_EXIT, 1))

    def test_closed_position_ignores_ticks(self):
        state, _ = opened()
        state, _ = step(state, tick(9, 40, 699, "1.00"))
        self.assertEqual(step(state, tick(9, 41, 710, "5.00")), (state, ()))

    def test_exit_limit_price_setting(self):
        from archie_rules.settings import Settings
        state, _ = opened()
        _, out = step(state, tick(9, 40, 702, "2.80", "2.90"), Settings(exit_limit_price="mid"))
        self.assertEqual(out[1].limit, D("2.85"))

    def test_premium_basis_setting(self):
        from archie_rules.settings import Settings
        state, _ = opened()
        # bid 1.00 is at the stop, but mid 1.10 is not
        state2, out = step(state, tick(9, 40, 699, "1.00", "1.20"), Settings(premium_basis="mid"))
        self.assertEqual((out, state2.open_quantity), ((), 2))


if __name__ == "__main__":
    unittest.main()
