"""Build the ticket (Proposal) nio sees for an ENTER signal."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from decimal import Decimal
from typing import Mapping, Optional

from .contracts import (
    C1Plan,
    Decision,
    OpenClose,
    OptionQuote,
    OrderType,
    Proposal,
    ProposalKind,
    ProposalLeg,
    ProtectiveStop,
    Right,
    Side,
    Signal,
)
from .position import protective_stop, ticket_price
from .rules import C1_PREMIUM_GAIN, CONTRACTS_PER_TICKER
from .settings import PLACEHOLDERS, Settings


def occ_symbol(ticker: str, expiry: date, right: Right, strike: Decimal) -> str:
    """OCC option symbol, the form Schwab uses, e.g. 'SPY   261215C00702000'."""
    return f"{ticker:<6}{expiry:%y%m%d}{right.value}{int(strike * 1000):08d}"


def proposal_id(signal_id: str, ticker: str, kind: ProposalKind) -> str:
    return hashlib.sha256(f"{signal_id}|{ticker}|{kind.value}".encode()).hexdigest()[:20]


def entry_proposals(
    signal: Signal,
    quotes: Mapping[str, OptionQuote],
    walls: Mapping[str, tuple[Optional[Decimal], Optional[datetime]]],
    settings: Settings = PLACEHOLDERS,
) -> tuple[Proposal, ...]:
    """One ENTRY proposal per leg: BUY 2 LIMIT at the live ask, with the
    protective stop and the C1 plan estimated from that ask (the stop is
    re-computed from the actual fill once it arrives)."""
    if signal.decision is not Decision.ENTER:
        raise ValueError("only an ENTER signal gets an entry proposal")
    proposals = []
    for leg in signal.legs:
        quote = quotes[leg.ticker]
        occ = occ_symbol(leg.ticker, leg.expiry, leg.right, leg.strike)
        if quote.contract != occ:
            raise ValueError(f"quote for {leg.ticker} is for {quote.contract}, not {occ}")
        stop, limit = protective_stop(quote.ask, settings)
        wall, wall_at = walls.get(leg.ticker, (None, None))
        proposals.append(
            Proposal(
                proposal_id=proposal_id(signal.signal_id, leg.ticker, ProposalKind.ENTRY),
                signal_id=signal.signal_id,
                kind=ProposalKind.ENTRY,
                ticker=leg.ticker,
                legs=(
                    ProposalLeg(occ, Side.BUY, OpenClose.OPEN, CONTRACTS_PER_TICKER, OrderType.LIMIT,
                                limit=quote.ask),
                ),
                quote=quote,
                protective_stop=ProtectiveStop(CONTRACTS_PER_TICKER, stop, limit),
                c1_plan=C1Plan(wall, wall_at, ticket_price(quote.ask * (1 + C1_PREMIUM_GAIN), settings)),
            )
        )
    return tuple(proposals)
