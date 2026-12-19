import dataclasses
import json
import unittest
from datetime import datetime

from archie_rules import schema
from archie_rules.contracts import (
    Bar, OpenClose, Order, OrderMode, OrderType, OvernightDirection, ProposalKind, Right, Side,
)
from archie_rules.overnight import overnight_signal
from archie_rules.proposal import entry_proposals, occ_symbol, tradingview_symbol
from archie_rules.contracts import OptionQuote
from archie_rules.rules import decide, entry
from tests.helpers import DAY, D, et, flat, minutes_until, session


class Overnight(unittest.TestCase):
    """Handoff: 'if SVX9 (adjusted 9-day IV) > SVX30 -> LONG; otherwise SHORT if the
    30-day 25-delta risk reversal rose vs the prior close, LONG if it fell'."""

    def test_rule(self):
        self.assertIs(overnight_signal(D(20), D(19), D(1), D(0)), OvernightDirection.LONG)
        self.assertIs(overnight_signal(D(18), D(19), D("-1"), D("-2")), OvernightDirection.SHORT)
        self.assertIs(overnight_signal(D(18), D(19), D("-3"), D("-2")), OvernightDirection.LONG)

    def test_svx9_equal_to_svx30_goes_to_risk_reversal(self):
        self.assertIs(overnight_signal(D(19), D(19), D(1), D(0)), OvernightDirection.SHORT)

    def test_unchanged_risk_reversal_follows_the_setting(self):
        self.assertIs(overnight_signal(D(18), D(19), D(1), D(1)), OvernightDirection.NO_POSITION)


class Proposals(unittest.TestCase):
    """Handoff: 'Each alert carries a TradingView link that opens the exact contract
    (symbol format OPRA:SPY261215C702.0)'."""

    def test_symbol_formats(self):
        self.assertEqual(tradingview_symbol("SPY", DAY, Right.CALL, D(702)), "OPRA:SPY261215C702.0")
        self.assertEqual(occ_symbol("SPY", DAY, Right.CALL, D(702)), "SPY   261215C00702000")

    def test_entry_proposals_buy_2_at_the_ask_with_stop(self):
        n = minutes_until(16, 0)
        spy = [D("701") + D("0.1") * i for i in range(n)]
        sig = entry(decide(session(spy, flat(601, n), flat(19, n))))
        quotes = {
            "SPY": OptionQuote(occ_symbol("SPY", DAY, Right.CALL, D(701)), D("1.98"), D("2.02"), et(9, 33)),
            "QQQ": OptionQuote(occ_symbol("QQQ", DAY, Right.CALL, D(601)), D("1.48"), D("1.50"), et(9, 33)),
        }
        props = entry_proposals(sig, quotes, {"SPY": (D(705), et(9, 30))})
        spy_p = props[0]
        self.assertEqual(spy_p.kind, ProposalKind.ENTRY)
        (leg,) = spy_p.legs
        self.assertEqual((leg.side, leg.open_close, leg.quantity, leg.order_type, leg.limit),
                         (Side.BUY, OpenClose.OPEN, 2, OrderType.LIMIT, D("2.02")))
        self.assertEqual((spy_p.protective_stop.stop, spy_p.protective_stop.limit), (D("1.01"), D("0.91")))
        self.assertEqual(spy_p.c1_plan.premium_target, D("2.83"))
        self.assertEqual(spy_p.c1_plan.wall_price, D(705))
        self.assertIn("OPRA%3ASPY261215C701.0", spy_p.tradingview_url)
        self.assertIsNone(props[1].c1_plan.wall_price)

    def test_no_entry_signal_has_no_proposal(self):
        n = minutes_until(16, 0)
        sig = decide(session(flat(701, n), flat(599, n), flat(19, n)))[0]
        with self.assertRaises(ValueError):
            entry_proposals(sig, {}, {})


class Contracts(unittest.TestCase):
    def order(self, **kw):
        base = dict(order_id="0b8f0d6e-0000-4000-8000-000000000001", proposal_id="p", approval_id="a",
                    mode=OrderMode.PREFLIGHT, symbol="SPY   261215C00702000", side=Side.BUY,
                    open_close=OpenClose.OPEN, quantity=2, order_type=OrderType.LIMIT, limit=D("2.02"), stop=None)
        base.update(kw)
        return Order(**base)

    def test_order_needs_an_approval(self):
        self.order()
        with self.assertRaises(ValueError):
            self.order(approval_id="")

    def test_stop_limit_needs_a_stop(self):
        with self.assertRaises(ValueError):
            self.order(order_type=OrderType.STOP_LIMIT, stop=None)

    def test_naive_times_are_rejected(self):
        with self.assertRaises(ValueError):
            Bar("SPY", datetime(2026, 12, 15, 14, 30), D(1), D(1), D(1), D(1))

    def test_committed_schemas_match_the_contracts(self):
        for name in schema.PUBLISHED:
            with self.subTest(name=name):
                committed = (schema.SCHEMA_DIR / f"{name.lower()}.schema.json").read_text()
                self.assertEqual(committed, schema.render(name))
                fields = [f.name for f in dataclasses.fields(getattr(__import__("archie_rules.contracts").contracts, name))]
                self.assertEqual(json.loads(committed)["required"], fields)


if __name__ == "__main__":
    unittest.main()
