import unittest

from archie_rules.contracts import Bias
from archie_rules.rules import bias
from tests.helpers import D


class BiasRule(unittest.TestCase):
    """Handoff: 'BULLISH (calls) = VIX below the Architect VIX pivot AND SPY and QQQ
    both green vs prior close. BEARISH (puts) = VIX at or above the pivot AND SPY and
    QQQ both red. Anything else = MIXED, no trade'."""

    def b(self, vix, spy, qqq):
        return bias(D(vix), D("20"), D(spy), D("700"), D(qqq), D("600"))

    def test_bullish_needs_vix_below_pivot_and_both_green(self):
        self.assertIs(self.b("19.99", "701", "601"), Bias.BULLISH)

    def test_bearish_needs_vix_at_or_above_pivot_and_both_red(self):
        self.assertIs(self.b("20.01", "699", "599"), Bias.BEARISH)

    def test_vix_exactly_at_pivot_is_the_bearish_side(self):
        self.assertIs(self.b("20", "699", "599"), Bias.BEARISH)
        self.assertIs(self.b("20", "701", "601"), Bias.MIXED)

    def test_one_ticker_disagreeing_is_mixed(self):
        self.assertIs(self.b("19", "701", "599"), Bias.MIXED)
        self.assertIs(self.b("21", "699", "601"), Bias.MIXED)

    def test_vix_side_disagreeing_with_prices_is_mixed(self):
        self.assertIs(self.b("21", "701", "601"), Bias.MIXED)
        self.assertIs(self.b("19", "699", "599"), Bias.MIXED)

    def test_unchanged_vs_prior_close_is_neither_green_nor_red(self):
        self.assertIs(self.b("19", "700", "601"), Bias.MIXED)
        self.assertIs(self.b("21", "699", "600"), Bias.MIXED)


if __name__ == "__main__":
    unittest.main()
