"""Archie's frozen morning 0DTE rules, as pure functions.

Source: nio's handoff "Archie: Architect 0DTE system handoff" (Dec 19, 2026),
section "Strategy rules (frozen for the paper test)". Nothing here reads the
clock, the network, the environment or files. Points the handoff leaves open
come from ``Settings`` and are recorded on every Signal.
"""

from __future__ import annotations

import decimal
import hashlib
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Iterable, Optional, Sequence
from zoneinfo import ZoneInfo

from .contracts import (
    Bar,
    Bias,
    CalendarEvent,
    Candle,
    Decision,
    GammaSnapshot,
    Leg,
    Reason,
    Right,
    SessionInputs,
    Signal,
    Window,
)
from .serialize import canonical_json
from .settings import PLACEHOLDERS, Settings

RULES_VERSION = "archie-morning-0dte/frozen-2026-12-14"

ET = ZoneInfo("America/New_York")

# "First completed 3-minute SPY candle (anchored at 9:30)"
SESSION_OPEN = time(9, 30)
SESSION_CLOSE = time(16, 0)
CANDLE_MINUTES = 3
# "Watch windows (ET): 9:30-9:49, 9:50-10:19, 10:20-10:50, 10:59-11:30,
#  one check at 13:59. No new entries at or after 14:00"
WINDOWS: tuple[tuple[Window, time, time], ...] = (
    (Window.W1, time(9, 30), time(9, 49)),
    (Window.W2, time(9, 50), time(10, 19)),
    (Window.W3, time(10, 20), time(10, 50)),
    (Window.W4, time(10, 59), time(11, 30)),
)
LATE_CHECK_AT = time(13, 59)
NO_NEW_ENTRIES_FROM = time(14, 0)
# "No entry 15 min either side of a high-impact US release; on FOMC days no
#  entries from 13:45"
BLACKOUT = timedelta(minutes=15)
FOMC_CUTOFF = time(13, 45)
# "2x SPY and 2x QQQ 0DTE"
TICKERS = ("SPY", "QQQ")
CONTRACTS_PER_TICKER = 2
# C1: "first significant positive Skylit gamma wall in the trade direction
#  (>=0.25% away; significant = >=10% of the largest value within 2%) or at
#  +40% premium, whichever comes first"
WALL_MIN_DISTANCE = Decimal("0.0025")
WALL_SIGNIFICANCE = Decimal("0.10")
WALL_REFERENCE_BAND = Decimal("0.02")
C1_PREMIUM_GAIN = Decimal("0.40")
# "Stop: Premium at or below 50% of entry". Ticket: "stop at 50% of entry,
#  limit at 45%"
STOP_FRACTION = Decimal("0.50")
STOP_LIMIT_FRACTION = Decimal("0.45")


def to_et(moment: datetime) -> datetime:
    return moment.astimezone(ET)


def et_datetime(session_date: date, at: time) -> datetime:
    return datetime.combine(session_date, at, tzinfo=ET)


# ---------------------------------------------------------------------------
# Bias


def bias(
    vix: Decimal,
    vix_pivot: Decimal,
    spy_last: Decimal,
    spy_prior_close: Decimal,
    qqq_last: Decimal,
    qqq_prior_close: Decimal,
) -> Bias:
    """BULLISH = VIX below the pivot AND SPY and QQQ both green vs prior close.
    BEARISH = VIX at or above the pivot AND SPY and QQQ both red.
    Anything else = MIXED."""
    spy_green, spy_red = spy_last > spy_prior_close, spy_last < spy_prior_close
    qqq_green, qqq_red = qqq_last > qqq_prior_close, qqq_last < qqq_prior_close
    if vix < vix_pivot and spy_green and qqq_green:
        return Bias.BULLISH
    if vix >= vix_pivot and spy_red and qqq_red:
        return Bias.BEARISH
    return Bias.MIXED


# ---------------------------------------------------------------------------
# Candles and windows


def three_minute_candles(bars: Iterable[Bar], symbol: str, session_date: date) -> tuple[Candle, ...]:
    """Completed 3-minute candles anchored at 9:30 ET, built from 1-minute bars.

    A candle is completed only when all three of its 1-minute bars are present.
    """
    open_et = et_datetime(session_date, SESSION_OPEN)
    close_et = et_datetime(session_date, SESSION_CLOSE)
    buckets: dict[int, dict[int, Bar]] = {}
    for bar in bars:
        if bar.symbol != symbol:
            continue
        start = to_et(bar.start)
        if start < open_et or start >= close_et:
            continue
        minutes = int((start - open_et).total_seconds() // 60)
        if (start - open_et).total_seconds() % 60:
            continue  # not on a minute boundary
        buckets.setdefault(minutes // CANDLE_MINUTES, {})[minutes % CANDLE_MINUTES] = bar
    candles = []
    for index in sorted(buckets):
        parts = buckets[index]
        if set(parts) != set(range(CANDLE_MINUTES)):
            continue
        ordered = [parts[i] for i in range(CANDLE_MINUTES)]
        start = open_et + timedelta(minutes=index * CANDLE_MINUTES)
        candles.append(
            Candle(
                start=start.astimezone(ordered[0].start.tzinfo),
                end=(start + timedelta(minutes=CANDLE_MINUTES)).astimezone(ordered[0].start.tzinfo),
                open=ordered[0].open,
                high=max(b.high for b in ordered),
                low=min(b.low for b in ordered),
                close=ordered[-1].close,
            )
        )
    return tuple(candles)


def late_check_candle_end(session_date: date) -> datetime:
    """End of the last 3-minute candle completed by the 13:59 check."""
    open_et = et_datetime(session_date, SESSION_OPEN)
    check = et_datetime(session_date, LATE_CHECK_AT)
    steps = int((check - open_et).total_seconds() // (CANDLE_MINUTES * 60))
    return open_et + timedelta(minutes=steps * CANDLE_MINUTES)


def window_for(candle: Candle, session_date: date, settings: Settings = PLACEHOLDERS) -> Optional[Window]:
    """The watch window a candle is judged in, or None if it is not judged."""
    end_et = to_et(candle.end)
    if end_et.date() != session_date:
        return None
    if end_et.time() >= NO_NEW_ENTRIES_FROM:
        return None
    if settings.late_check == "last_completed" and end_et == late_check_candle_end(session_date):
        return Window.LATE_CHECK
    moment = end_et if settings.window_membership == "close_inside" else to_et(candle.start)
    t = moment.time()
    for window, start, end in WINDOWS:
        if start <= t <= end:
            return window
    return None


def candle_in_direction(candle: Candle, direction: Bias, previous: Optional[Candle], settings: Settings) -> bool:
    if settings.candle_direction == "close_vs_open":
        reference = candle.open
    else:
        if previous is None:
            return False
        reference = previous.close
    if direction is Bias.BULLISH:
        return candle.close > reference
    if direction is Bias.BEARISH:
        return candle.close < reference
    return False


# ---------------------------------------------------------------------------
# News blackout


def in_news_blackout(at: datetime, events: Iterable[CalendarEvent], settings: Settings = PLACEHOLDERS) -> bool:
    if settings.blackout_edge == "inclusive":
        return any(e.high_impact and abs(at - e.at) <= BLACKOUT for e in events)
    return any(e.high_impact and abs(at - e.at) < BLACKOUT for e in events)


def after_fomc_cutoff(at: datetime, events: Iterable[CalendarEvent]) -> bool:
    at_et = to_et(at)
    fomc_today = any(e.fomc and to_et(e.at).date() == at_et.date() for e in events)
    return fomc_today and at_et.time() >= FOMC_CUTOFF


# ---------------------------------------------------------------------------
# Strike and C1 wall


def strike(price: Decimal, settings: Settings = PLACEHOLDERS) -> Decimal:
    """'strike = price at entry rounded to $1'."""
    return price.quantize(Decimal("1"), rounding=getattr(decimal, settings.strike_rounding))


def c1_wall(
    snapshot: Optional[GammaSnapshot],
    price: Decimal,
    direction: Bias,
    settings: Settings = PLACEHOLDERS,
) -> Optional[Decimal]:
    """First significant positive gamma wall in the trade direction, or None.

    Significant = at least 10% of the largest value within 2% of price; the
    wall must be at least 0.25% away from price.
    """
    if snapshot is None or direction is Bias.MIXED:
        return None
    band = [lv for lv in snapshot.levels if abs(lv.strike - price) <= WALL_REFERENCE_BAND * price]
    if settings.wall_reference == "positive_only":
        values = [lv.value for lv in band if lv.value > 0]
    else:
        values = [abs(lv.value) for lv in band]
    if not values:
        return None
    threshold = WALL_SIGNIFICANCE * max(values)
    if direction is Bias.BULLISH:
        candidates = [lv for lv in snapshot.levels if lv.strike >= price * (1 + WALL_MIN_DISTANCE)]
    else:
        candidates = [lv for lv in snapshot.levels if lv.strike <= price * (1 - WALL_MIN_DISTANCE)]
    walls = [lv for lv in candidates if lv.value > 0 and lv.value >= threshold]
    if not walls:
        return None
    return min(walls, key=lambda lv: abs(lv.strike - price)).strike


# ---------------------------------------------------------------------------
# Decision


def _close_at(bars: Sequence[Bar], symbol: str, candle_end: datetime) -> Optional[Decimal]:
    """Close of the symbol's 1-minute bar that ends at the candle's close."""
    minute = candle_end - timedelta(minutes=1)
    for bar in bars:
        if bar.symbol == symbol and bar.start == minute:
            return bar.close
    return None


def inputs_digest(inputs: SessionInputs, settings: Settings, rules_version: str) -> str:
    payload = canonical_json({"inputs": inputs, "settings": settings.snapshot(), "rules_version": rules_version})
    return hashlib.sha256(payload.encode()).hexdigest()


def signal_id(session_date: date, rules_version: str, evaluated_at: datetime) -> str:
    key = f"{session_date.isoformat()}|{rules_version}|{canonical_json(evaluated_at)}"
    return hashlib.sha256(key.encode()).hexdigest()[:20]


def decide(
    inputs: SessionInputs,
    settings: Settings = PLACEHOLDERS,
    rules_version: str = RULES_VERSION,
) -> tuple[Signal, ...]:
    """One Signal per judged 3-minute candle; at most one ENTER per session."""
    session_date = inputs.session_date
    bars = tuple(inputs.bars)
    candles = three_minute_candles(bars, "SPY", session_date)
    digest = inputs_digest(inputs, settings, rules_version)
    snapshot = settings.snapshot()
    plan = inputs.plan
    signals: list[Signal] = []
    entered = False
    previous: Optional[Candle] = None
    for candle in candles:
        window = window_for(candle, session_date, settings)
        if window is None:
            previous = candle
            continue
        at = candle.end
        vix = _close_at(bars, "VIX", at)
        spy_last = candle.close
        qqq_last = _close_at(bars, "QQQ", at)
        pivot = plan.vix_pivot if plan is not None else None
        day_bias = Bias.MIXED
        if pivot is not None and vix is not None and qqq_last is not None:
            day_bias = bias(vix, pivot, spy_last, inputs.spy_prior_close, qqq_last, inputs.qqq_prior_close)

        if plan is None:
            reason = Reason.PLAN_MISSING
        elif plan.plan_date != session_date:
            reason = Reason.PLAN_STALE
        elif vix is None or qqq_last is None:
            reason = Reason.MISSING_DATA
        elif entered:
            reason = Reason.ALREADY_TRADED
        elif day_bias is Bias.MIXED:
            reason = Reason.MIXED_BIAS
        elif not candle_in_direction(candle, day_bias, previous, settings):
            reason = Reason.CANDLE_AGAINST_BIAS
        elif in_news_blackout(at, inputs.calendar, settings):
            reason = Reason.NEWS_BLACKOUT
        elif after_fomc_cutoff(at, inputs.calendar):
            reason = Reason.FOMC_CUTOFF
        else:
            reason = Reason.NONE

        legs: tuple[Leg, ...] = ()
        if reason is Reason.NONE:
            entered = True
            right = Right.CALL if day_bias is Bias.BULLISH else Right.PUT
            assert qqq_last is not None
            legs = (
                Leg("SPY", spy_last, strike(spy_last, settings), right, session_date),
                Leg("QQQ", qqq_last, strike(qqq_last, settings), right, session_date),
            )
        signals.append(
            Signal(
                signal_id=signal_id(session_date, rules_version, at),
                rules_version=rules_version,
                inputs_digest=digest,
                session_date=session_date,
                evaluated_at=at,
                window=window,
                bias=day_bias,
                vix=vix,
                vix_pivot=pivot,
                spy_last=spy_last,
                spy_prior_close=inputs.spy_prior_close,
                qqq_last=qqq_last,
                qqq_prior_close=inputs.qqq_prior_close,
                candle=candle,
                decision=Decision.ENTER if reason is Reason.NONE else Decision.NO_ENTRY,
                reason=reason,
                legs=legs,
                settings=snapshot,
            )
        )
        previous = candle
    return tuple(signals)


def entry(signals: Iterable[Signal]) -> Optional[Signal]:
    """The session's ENTER signal, if any."""
    return next((s for s in signals if s.decision is Decision.ENTER), None)
