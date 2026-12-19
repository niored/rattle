"""Position rules for one ticker's 2 contracts: C1, runner (C2) and stop.

Handoff rules:
- C1 is sold at the first significant gamma wall in the trade direction or at
  +40% premium, whichever comes first.
- C2 (runner) is held to the close.
- Premium at or below 50% of entry: everything still open is closed.
Order tickets:
- Entry: BUY 2 LIMIT at the live ask, then SELL 2 STOP-LIMIT, stop at 50% of
  entry, limit at 45%.
- At C1: cancel the 2-lot stop, SELL 1 LIMIT, re-place a 1-lot stop-limit for
  the runner.

``step`` is a pure function: (state, tick) -> (new state, instructions).
"""

from __future__ import annotations

import decimal
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from .contracts import Bias, OptionQuote, OrderType, ProposalKind
from .rules import (
    C1_PREMIUM_GAIN,
    CONTRACTS_PER_TICKER,
    STOP_FRACTION,
    STOP_LIMIT_FRACTION,
    to_et,
)
from .settings import PLACEHOLDERS, Settings

TICK = Decimal("0.01")


class Action(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    CANCEL = "CANCEL"
    # The resting broker stop-limit is what executes a stop; the engine only
    # records that the rule's condition was met.
    STOP_CONDITION_MET = "STOP_CONDITION_MET"


class Status(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


@dataclass(frozen=True)
class Instruction:
    at: datetime
    kind: ProposalKind
    action: Action
    quantity: int
    order_type: Optional[OrderType]
    limit: Optional[Decimal] = None
    stop: Optional[Decimal] = None
    note: str = ""


@dataclass(frozen=True)
class Tick:
    at: datetime
    underlying: Decimal
    quote: OptionQuote


@dataclass(frozen=True)
class PositionState:
    ticker: str
    contract: str
    direction: Bias
    entry_premium: Decimal
    open_quantity: int
    wall: Optional[Decimal]
    status: Status = Status.OPEN
    c1_reason: str = ""
    exit_reason: str = ""


def ticket_price(value: Decimal, settings: Settings = PLACEHOLDERS) -> Decimal:
    return value.quantize(TICK, rounding=getattr(decimal, settings.ticket_price_rounding))


def premium_mark(quote: OptionQuote, settings: Settings = PLACEHOLDERS) -> Optional[Decimal]:
    if settings.premium_basis == "bid":
        return quote.bid
    if settings.premium_basis == "mid":
        return (quote.bid + quote.ask) / 2
    return quote.last


def exit_limit(quote: OptionQuote, settings: Settings = PLACEHOLDERS) -> Decimal:
    """Limit price for the C1 sale and the runner exit (Q6)."""
    if settings.exit_limit_price == "mid":
        value = (quote.bid + quote.ask) / 2
    elif settings.exit_limit_price == "last" and quote.last is not None:
        value = quote.last
    else:
        value = quote.bid
    return ticket_price(value, settings)


def protective_stop(entry_premium: Decimal, settings: Settings = PLACEHOLDERS) -> tuple[Decimal, Decimal]:
    """(stop, limit) for the SELL STOP-LIMIT: 50% and 45% of entry."""
    return (
        ticket_price(entry_premium * STOP_FRACTION, settings),
        ticket_price(entry_premium * STOP_LIMIT_FRACTION, settings),
    )


def entry_instruction(at: datetime, ask: Decimal) -> Instruction:
    """BUY 2 LIMIT at the live ask."""
    return Instruction(at, ProposalKind.ENTRY, Action.BUY, CONTRACTS_PER_TICKER, OrderType.LIMIT, limit=ask)


def open_position(
    ticker: str,
    contract: str,
    direction: Bias,
    fill_price: Decimal,
    filled_at: datetime,
    wall: Optional[Decimal],
    settings: Settings = PLACEHOLDERS,
) -> tuple[PositionState, tuple[Instruction, ...]]:
    """After the entry fill: SELL 2 STOP-LIMIT at 50% / 45% of entry."""
    if direction is Bias.MIXED:
        raise ValueError("a position needs a BULLISH or BEARISH direction")
    stop, limit = protective_stop(fill_price, settings)
    state = PositionState(ticker, contract, direction, fill_price, CONTRACTS_PER_TICKER, wall)
    return state, (
        Instruction(filled_at, ProposalKind.ENTRY, Action.SELL, CONTRACTS_PER_TICKER, OrderType.STOP_LIMIT,
                    limit=limit, stop=stop, note="protective stop"),
    )


def _wall_reached(state: PositionState, underlying: Decimal) -> bool:
    if state.wall is None:
        return False
    if state.direction is Bias.BULLISH:
        return underlying >= state.wall
    return underlying <= state.wall


def step(
    state: PositionState, tick: Tick, settings: Settings = PLACEHOLDERS
) -> tuple[PositionState, tuple[Instruction, ...]]:
    if state.status is Status.CLOSED:
        return state, ()
    mark = premium_mark(tick.quote, settings)
    at = tick.at
    stop, limit = protective_stop(state.entry_premium, settings)

    # Stop: premium at or below 50% of entry closes everything still open.
    if mark is not None and mark <= state.entry_premium * STOP_FRACTION:
        qty = state.open_quantity
        return (
            replace(state, open_quantity=0, status=Status.CLOSED, exit_reason="STOP"),
            (Instruction(at, ProposalKind.STOP_EXIT, Action.STOP_CONDITION_MET, qty, OrderType.STOP_LIMIT,
                         limit=limit, stop=stop, note="premium at or below 50% of entry"),),
        )

    instructions: list[Instruction] = []
    # C1: first gamma wall or +40% premium, whichever comes first.
    if state.open_quantity == CONTRACTS_PER_TICKER:
        wall_hit = _wall_reached(state, tick.underlying)
        premium_hit = mark is not None and mark >= state.entry_premium * (1 + C1_PREMIUM_GAIN)
        if wall_hit or premium_hit:
            reason = "WALL" if wall_hit else "PREMIUM_40"
            sell_at = exit_limit(tick.quote, settings)
            instructions += [
                Instruction(at, ProposalKind.C1_SELL, Action.CANCEL, CONTRACTS_PER_TICKER, OrderType.STOP_LIMIT,
                            limit=limit, stop=stop, note="cancel the 2-lot stop"),
                Instruction(at, ProposalKind.C1_SELL, Action.SELL, 1, OrderType.LIMIT, limit=sell_at,
                            note=f"C1 at {reason}"),
                Instruction(at, ProposalKind.C1_SELL, Action.SELL, 1, OrderType.STOP_LIMIT, limit=limit, stop=stop,
                            note="re-place a 1-lot stop-limit for the runner"),
            ]
            state = replace(state, open_quantity=1, c1_reason=reason)

    # Runner: held to the close; exit ticket at the runner exit time (Q11).
    if to_et(at).time() >= settings.runner_exit_time and state.open_quantity > 0:
        qty = state.open_quantity
        sell_at = exit_limit(tick.quote, settings)
        instructions += [
            Instruction(at, ProposalKind.RUNNER_EXIT, Action.CANCEL, qty, OrderType.STOP_LIMIT, limit=limit,
                        stop=stop, note="cancel the resting stop"),
            Instruction(at, ProposalKind.RUNNER_EXIT, Action.SELL, qty, OrderType.LIMIT, limit=sell_at,
                        note="runner held to the close"),
        ]
        state = replace(state, open_quantity=0, status=Status.CLOSED, exit_reason="CLOSE")

    return state, tuple(instructions)
