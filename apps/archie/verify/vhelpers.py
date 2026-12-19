"""Independent fixtures for verifying archie_rules against nio's handoff."""
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo

from archie_rules.contracts import Bar, CalendarEvent, OptionQuote, Plan, SessionInputs

ET = ZoneInfo("America/New_York")
DAY = date(2026, 12, 15)  # a Tuesday
N_CANDLES = 95            # 9:30 .. 14:15


def et(h, m, d=DAY):
    return datetime(d.year, d.month, d.day, h, m, tzinfo=ET)


def candle_index(h, m):
    """Index of the 3-minute candle (anchored 9:30) that ENDS at h:m."""
    mins = (h * 60 + m) - (9 * 60 + 30)
    assert mins % 3 == 0 and mins >= 3
    return mins // 3 - 1


def session(spec=None, *, base=("101", "15", "201"), pivot="16", spy_prior="100", qqq_prior="200",
            calendar=(), plan_date=DAY):
    """Build SessionInputs.

    base = (spy, vix, qqq) level used for flat candles (open == close).
    spec maps candle index -> dict(spy_open, spy_close, vix, qqq): the values at
    the candle's close (VIX and QQQ are the close of the 1-minute bar ending at
    the candle's close).
    """
    spec = spec or {}
    bars = []
    start0 = et(9, 30)
    for i in range(N_CANDLES):
        s = spec.get(i, {})
        so = D(s.get("spy_open", base[0])); sc = D(s.get("spy_close", s.get("spy_open", base[0])))
        vx = D(s.get("vix", base[1])); qq = D(s.get("qqq", base[2]))
        for k in range(3):
            t = start0 + timedelta(minutes=3 * i + k)
            o = so if k == 0 else (so if k == 1 else so)
            c = sc if k == 2 else so
            bars.append(Bar("SPY", t, o, max(o, c), min(o, c), c))
            bars.append(Bar("VIX", t, vx, vx, vx, vx))
            bars.append(Bar("QQQ", t, qq, qq, qq, qq))
    plan = Plan(plan_date=plan_date, vix_pivot=D(pivot)) if plan_date is not None else None
    return SessionInputs(session_date=DAY, plan=plan, spy_prior_close=D(spy_prior),
                         qqq_prior_close=D(qqq_prior), bars=tuple(bars), calendar=tuple(calendar))


def event(h, m, *, high=True, fomc=False, title="CPI"):
    return CalendarEvent(at=et(h, m), title=title, high_impact=high, fomc=fomc)


def quote(contract, price, at=None):
    """A quote whose bid, ask and last are all equal, so the open premium-basis
    setting does not change the result."""
    p = D(price)
    return OptionQuote(contract=contract, bid=p, ask=p, at=at or et(10, 0), last=p)
