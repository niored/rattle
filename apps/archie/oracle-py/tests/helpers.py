"""Builders for synthetic sessions. Times are ET wall-clock, stored as UTC."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Sequence

from archie_rules.contracts import Bar, CalendarEvent, Plan, SessionInputs
from archie_rules.rules import ET

DAY = date(2026, 12, 15)  # a Tuesday, EST (UTC-5)
D = Decimal


def et(hh: int, mm: int, day: date = DAY) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=ET).astimezone(timezone.utc)


def bars(symbol: str, closes: Sequence, start: tuple[int, int] = (9, 30), day: date = DAY) -> list[Bar]:
    """One 1-minute bar per close; each bar opens at the previous close."""
    out = []
    first = et(*start, day=day)
    prev = D(str(closes[0]))
    for i, c in enumerate(closes):
        c = D(str(c))
        out.append(Bar(symbol, first + timedelta(minutes=i), prev, max(prev, c), min(prev, c), c))
        prev = c
    return out


def flat(value, minutes: int) -> list:
    return [value] * minutes


def minutes_until(hh: int, mm: int) -> int:
    return (hh * 60 + mm) - (9 * 60 + 30)


def session(
    spy: Sequence,
    qqq: Sequence,
    vix: Sequence,
    pivot="20",
    spy_prior="700",
    qqq_prior="600",
    calendar: Sequence[CalendarEvent] = (),
    plan_date: date | None = DAY,
    day: date = DAY,
) -> SessionInputs:
    plan = None if plan_date is None else Plan(plan_date=plan_date, vix_pivot=D(pivot))
    return SessionInputs(
        session_date=day,
        plan=plan,
        spy_prior_close=D(spy_prior),
        qqq_prior_close=D(qqq_prior),
        bars=tuple(bars("SPY", spy, day=day) + bars("QQQ", qqq, day=day) + bars("VIX", vix, day=day)),
        calendar=tuple(calendar),
    )
