"""Shared contracts for the Archie service.

Every record is a frozen dataclass. Money and prices are ``Decimal``; times are
timezone-aware ``datetime`` values (stored and serialized in UTC). The rules
engine reads these records and never anything else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Mapping, Optional


class Bias(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    MIXED = "MIXED"


class Right(str, Enum):
    CALL = "C"
    PUT = "P"


class Decision(str, Enum):
    ENTER = "ENTER"
    NO_ENTRY = "NO_ENTRY"


class Reason(str, Enum):
    """Why a candle did not produce an entry (or ``NONE`` when it did)."""

    NONE = "NONE"
    PLAN_MISSING = "PLAN_MISSING"
    PLAN_STALE = "PLAN_STALE"
    MISSING_DATA = "MISSING_DATA"
    ALREADY_TRADED = "ALREADY_TRADED"
    MIXED_BIAS = "MIXED_BIAS"
    CANDLE_AGAINST_BIAS = "CANDLE_AGAINST_BIAS"
    NEWS_BLACKOUT = "NEWS_BLACKOUT"
    FOMC_CUTOFF = "FOMC_CUTOFF"


class Window(str, Enum):
    W1 = "W1"  # 9:30-9:49 ET
    W2 = "W2"  # 9:50-10:19 ET
    W3 = "W3"  # 10:20-10:50 ET
    W4 = "W4"  # 10:59-11:30 ET
    LATE_CHECK = "LATE_CHECK"  # the one check at 13:59 ET


class OvernightDirection(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    NO_POSITION = "NO_POSITION"


class ProposalKind(str, Enum):
    ENTRY = "ENTRY"
    C1_SELL = "C1_SELL"
    RUNNER_EXIT = "RUNNER_EXIT"
    STOP_EXIT = "STOP_EXIT"


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OpenClose(str, Enum):
    OPEN = "OPEN"
    CLOSE = "CLOSE"


class OrderType(str, Enum):
    LIMIT = "LIMIT"
    STOP_LIMIT = "STOP_LIMIT"


class OrderMode(str, Enum):
    PREFLIGHT = "PREFLIGHT"
    LIVE = "LIVE"


class OrderEventKind(str, Enum):
    CREATED = "CREATED"
    PREFLIGHT_OK = "PREFLIGHT_OK"
    PREFLIGHT_REJECTED = "PREFLIGHT_REJECTED"
    SUBMITTED = "SUBMITTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIAL_FILL = "PARTIAL_FILL"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


def _require_aware(name: str, value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")


# ---------------------------------------------------------------------------
# Inputs


@dataclass(frozen=True)
class Plan:
    """The Architect's pre-market plan for one session."""

    plan_date: date
    vix_pivot: Decimal
    levels: tuple[Decimal, ...] = ()
    note: str = ""
    entered_by: str = ""
    entered_at: Optional[datetime] = None


@dataclass(frozen=True)
class Bar:
    """One 1-minute bar. ``start`` is the bar's opening minute."""

    symbol: str
    start: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal

    def __post_init__(self) -> None:
        _require_aware("Bar.start", self.start)


@dataclass(frozen=True)
class OptionQuote:
    contract: str
    bid: Decimal
    ask: Decimal
    at: datetime
    last: Optional[Decimal] = None

    def __post_init__(self) -> None:
        _require_aware("OptionQuote.at", self.at)


@dataclass(frozen=True)
class GammaLevel:
    strike: Decimal
    value: Decimal


@dataclass(frozen=True)
class GammaSnapshot:
    symbol: str
    at: datetime
    levels: tuple[GammaLevel, ...]

    def __post_init__(self) -> None:
        _require_aware("GammaSnapshot.at", self.at)


@dataclass(frozen=True)
class CalendarEvent:
    at: datetime
    title: str
    high_impact: bool
    fomc: bool = False

    def __post_init__(self) -> None:
        _require_aware("CalendarEvent.at", self.at)


@dataclass(frozen=True)
class SessionInputs:
    """Everything the engine may read for one morning session."""

    session_date: date
    plan: Optional[Plan]
    spy_prior_close: Decimal
    qqq_prior_close: Decimal
    bars: tuple[Bar, ...]
    calendar: tuple[CalendarEvent, ...] = ()


# ---------------------------------------------------------------------------
# Signal


@dataclass(frozen=True)
class Candle:
    start: datetime
    end: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class Leg:
    ticker: str
    underlying_price: Decimal
    strike: Decimal
    right: Right
    expiry: date


@dataclass(frozen=True)
class Signal:
    signal_id: str
    rules_version: str
    inputs_digest: str
    session_date: date
    evaluated_at: datetime
    window: Window
    bias: Bias
    vix: Optional[Decimal]
    vix_pivot: Optional[Decimal]
    spy_last: Optional[Decimal]
    spy_prior_close: Decimal
    qqq_last: Optional[Decimal]
    qqq_prior_close: Decimal
    candle: Candle
    decision: Decision
    reason: Reason
    legs: tuple[Leg, ...]
    settings: Mapping[str, Mapping[str, object]] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Proposal (the ticket shown to nio)


@dataclass(frozen=True)
class ProposalLeg:
    symbol: str  # OCC/Schwab form, e.g. 'SPY   261215C00702000'
    side: Side
    open_close: OpenClose
    quantity: int
    order_type: OrderType
    limit: Decimal
    stop: Optional[Decimal] = None


@dataclass(frozen=True)
class ProtectiveStop:
    quantity: int
    stop: Decimal
    limit: Decimal


@dataclass(frozen=True)
class C1Plan:
    wall_price: Optional[Decimal]
    gamma_snapshot_at: Optional[datetime]
    premium_target: Decimal


@dataclass(frozen=True)
class Proposal:
    proposal_id: str
    signal_id: str
    kind: ProposalKind
    ticker: str
    legs: tuple[ProposalLeg, ...]
    quote: OptionQuote
    protective_stop: Optional[ProtectiveStop]
    c1_plan: Optional[C1Plan]


# ---------------------------------------------------------------------------
# Order


@dataclass(frozen=True)
class OrderEvent:
    kind: OrderEventKind
    at: datetime
    broker_reply: str = ""

    def __post_init__(self) -> None:
        _require_aware("OrderEvent.at", self.at)


@dataclass(frozen=True)
class Order:
    """One order previewed with, or sent to, the broker (Schwab Trader API).

    ``order_id`` is Archie's own id. ``broker_order_id`` is Schwab's, read from
    the Location header of the placement reply; an order that fills instantly
    may come back without one, and is then found by listing today's orders,
    never by sending it again. PREFLIGHT means Schwab's previewOrder call only.
    An order with no approval from nio cannot be built.
    """

    order_id: str
    proposal_id: str
    approval_id: str
    mode: OrderMode
    symbol: str
    side: Side
    open_close: OpenClose
    quantity: int
    order_type: OrderType
    limit: Decimal
    stop: Optional[Decimal]
    tif: str = "DAY"
    broker_order_id: Optional[str] = None
    events: tuple[OrderEvent, ...] = ()

    def __post_init__(self) -> None:
        if not self.approval_id:
            raise ValueError("an order needs an approval from nio (approval_id)")
        if not self.order_id:
            raise ValueError("order_id is required")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if self.order_type is OrderType.STOP_LIMIT and self.stop is None:
            raise ValueError("a STOP_LIMIT order needs a stop price")
