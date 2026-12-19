"""Settings for every point the handoff leaves open.

None of these is a trading rule. Each one names the Milestone 0 open question
that will settle it, carries a placeholder value, and stays unconfirmed until
nio answers. Every Signal records the settings it was decided with.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from datetime import time
from decimal import Decimal


# Field name -> (Milestone 0 question, what the setting decides)
QUESTIONS: dict[str, tuple[str, str]] = {
    "window_membership": ("Q5", "Which 3-minute candles belong to a watch window"),
    "late_check": ("Q5", "Which candle the one 13:59 check judges"),
    "candle_direction": ("Q5", "What 'closes in the trade direction' compares"),
    "strike_rounding": ("Q6", "How a price ending in .50 rounds to a $1 strike"),
    "premium_basis": ("Q6", "Which option price is judged for +40% and the 50% stop"),
    "ticket_price_rounding": ("Q6", "How stop and limit prices round to the $0.01 tick"),
    "wall_reference": ("Q7", "Which gamma values count toward 'the largest value within 2%'"),
    "wall_trigger": ("Q7", "When the underlying has reached the C1 wall"),
    "exit_limit_price": ("Q6", "Limit price on the C1 sale and the runner exit tickets"),
    "blackout_edge": ("Q12", "Whether a release exactly 15 minutes away blocks entry"),
    "runner_exit_time": ("Q11", "When the runner's exit ticket goes out before expiry"),
    "overnight_rr_unchanged": ("Q15", "Overnight direction when SVX9 <= SVX30 and the risk reversal is unchanged"),
}


@dataclass(frozen=True)
class Settings:
    # Q5. "close_inside": a candle belongs to the window its close time falls in.
    #     "start_inside": a candle belongs to the window its start time falls in.
    window_membership: str = "close_inside"
    # Q5. "last_completed": the 13:59 check judges the last candle completed by 13:59.
    late_check: str = "last_completed"
    # Q5. "close_vs_open": a bullish candle closes above its open (bearish: below).
    #     "close_vs_prior_candle": closes above (below) the previous candle's close.
    candle_direction: str = "close_vs_open"
    # Q6. Python decimal rounding mode name used for the $1 strike.
    strike_rounding: str = "ROUND_HALF_UP"
    # Q6. "bid", "mid" or "last".
    premium_basis: str = "bid"
    # Q6. Python decimal rounding mode name used for ticket prices.
    ticket_price_rounding: str = "ROUND_HALF_UP"
    # Q6. "bid", "mid" or "last": limit on the C1 SELL 1 LIMIT and runner exit.
    exit_limit_price: str = "bid"
    # Q12. "inclusive": a release exactly 15 minutes away still blocks entry.
    blackout_edge: str = "inclusive"
    # Q7. "positive_only": the 2% reference is the largest positive value.
    #     "absolute": the largest absolute value, positive or negative.
    wall_reference: str = "positive_only"
    # Q7. "touch": the underlying trades at or through the wall price.
    wall_trigger: str = "touch"
    # Q11. ET time at which the runner (and anything still open) is exited.
    runner_exit_time: time = time(15, 55)
    # Q15. Direction when the overnight rule's risk reversal did not change.
    overnight_rr_unchanged: str = "NO_POSITION"
    # Names of settings nio has confirmed. Everything else is a placeholder.
    confirmed: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        unknown = set(self.confirmed) - set(QUESTIONS)
        if unknown:
            raise ValueError(f"unknown settings marked confirmed: {sorted(unknown)}")
        allowed = {
            "window_membership": {"close_inside", "start_inside"},
            "late_check": {"last_completed"},
            "candle_direction": {"close_vs_open", "close_vs_prior_candle"},
            "strike_rounding": {"ROUND_HALF_UP", "ROUND_HALF_DOWN", "ROUND_HALF_EVEN"},
            "premium_basis": {"bid", "mid", "last"},
            "ticket_price_rounding": {"ROUND_HALF_UP", "ROUND_HALF_DOWN", "ROUND_HALF_EVEN", "ROUND_DOWN", "ROUND_UP"},
            "exit_limit_price": {"bid", "mid", "last"},
            "blackout_edge": {"inclusive", "exclusive"},
            "wall_reference": {"positive_only", "absolute"},
            "wall_trigger": {"touch"},
            "overnight_rr_unchanged": {"LONG", "SHORT", "NO_POSITION"},
        }
        for name, values in allowed.items():
            if getattr(self, name) not in values:
                raise ValueError(f"{name} must be one of {sorted(values)}")

    def confirm(self, *names: str) -> "Settings":
        return replace(self, confirmed=frozenset(self.confirmed) | frozenset(names))

    @property
    def all_confirmed(self) -> bool:
        return set(QUESTIONS) <= set(self.confirmed)

    def snapshot(self) -> dict[str, dict[str, object]]:
        """Settings as recorded on every Signal: value, question, confirmed."""
        out: dict[str, dict[str, object]] = {}
        for f in fields(self):
            if f.name == "confirmed":
                continue
            value = getattr(self, f.name)
            if isinstance(value, time):
                value = value.strftime("%H:%M")
            elif isinstance(value, Decimal):
                value = str(value)
            out[f.name] = {
                "value": value,
                "question": QUESTIONS[f.name][0],
                "confirmed": f.name in self.confirmed,
            }
        return out


PLACEHOLDERS = Settings()
