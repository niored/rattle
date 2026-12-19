import unittest

from archie_rules.contracts import Bias, GammaLevel, GammaSnapshot
from archie_rules.rules import c1_wall
from archie_rules.settings import Settings
from tests.helpers import D, et


def snap(*levels):
    return GammaSnapshot("SPY", et(9, 50), tuple(GammaLevel(D(str(k)), D(str(v))) for k, v in levels))


class C1Wall(unittest.TestCase):
    """Handoff: 'Sold at the first significant positive Skylit gamma wall in the trade
    direction (>=0.25% away; significant = >=10% of the largest value within 2%)'."""

    def test_nearest_significant_positive_wall_above_for_calls(self):
        s = snap((700, 1000), (703, 50), (705, 200), (708, 900))
        self.assertEqual(c1_wall(s, D(700), Bias.BULLISH), D(705))

    def test_nearest_significant_positive_wall_below_for_puts(self):
        s = snap((700, 1000), (697, 50), (695, 200), (690, 900))
        self.assertEqual(c1_wall(s, D(700), Bias.BEARISH), D(695))

    def test_exactly_025_percent_away_counts_and_closer_does_not(self):
        s = snap((700, 1000), (701.75, 500))
        self.assertEqual(c1_wall(s, D(700), Bias.BULLISH), D("701.75"))
        s = snap((700, 1000), (701.74, 500))
        self.assertIsNone(c1_wall(s, D(700), Bias.BULLISH))

    def test_exactly_10_percent_of_the_largest_value_counts(self):
        s = snap((700, 1000), (705, 100))
        self.assertEqual(c1_wall(s, D(700), Bias.BULLISH), D(705))
        s = snap((700, 1000), (705, "99.99"))
        self.assertIsNone(c1_wall(s, D(700), Bias.BULLISH))

    def test_reference_is_the_largest_value_within_2_percent(self):
        # 715 is more than 2% away, so its 5000 does not raise the bar.
        s = snap((700, 1000), (705, 150), (715, 5000))
        self.assertEqual(c1_wall(s, D(700), Bias.BULLISH), D(705))

    def test_negative_gamma_is_never_a_wall(self):
        s = snap((700, 1000), (704, -800), (706, 300))
        self.assertEqual(c1_wall(s, D(700), Bias.BULLISH), D(706))

    def test_absolute_reference_setting(self):
        s = snap((700, -5000), (705, 300))
        self.assertEqual(c1_wall(s, D(700), Bias.BULLISH), D(705))
        self.assertIsNone(c1_wall(s, D(700), Bias.BULLISH, Settings(wall_reference="absolute")))

    def test_no_snapshot_or_mixed_gives_no_wall(self):
        self.assertIsNone(c1_wall(None, D(700), Bias.BULLISH))
        self.assertIsNone(c1_wall(snap((705, 1)), D(700), Bias.MIXED))


if __name__ == "__main__":
    unittest.main()
