"""Parity check: the Rust engine (archie-decide) against this Python reference.

Generates seeded random sessions (trend, chop, blackouts, FOMC days, stale
plans, missing bars, pivots around VIX), runs both engines, and compares every
signal's time, window, bias, decision, reason and legs.

    cd apps/archie && cargo build --release --manifest-path engine/Cargo.toml
    cd oracle-py && python3 parity.py ../engine/target/release/archie-decide [sessions]
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal

from archie_rules.contracts import Bar, CalendarEvent, Plan, SessionInputs
from archie_rules.rules import decide
from archie_rules.serialize import canonical_json
from tests.helpers import et

DAYS = [date(2026, 12, 15), date(2026, 7, 14), date(2026, 3, 9), date(2026, 11, 2), date(2027, 1, 20)]


def walk(rng: random.Random, start: Decimal, n: int, step: str, drift: float) -> list[Decimal]:
    out, value = [], start
    for _ in range(n):
        value += Decimal(step) * Decimal(rng.choice([-2, -1, 0, 1, 2]) + (1 if rng.random() < drift else 0))
        out.append(value)
    return out


def bars(symbol: str, closes: list[Decimal], day: date) -> list[Bar]:
    first, prev, out = et(9, 28, day), closes[0], []
    for i, c in enumerate(closes):
        out.append(Bar(symbol, first + timedelta(minutes=i), prev, max(prev, c), min(prev, c), c))
        prev = c
    return out


def session(rng: random.Random) -> SessionInputs:
    day = rng.choice(DAYS)
    n = 392
    drift = rng.choice([0.2, 0.5, 0.8])
    spy = walk(rng, Decimal("700.00"), n, "0.05", drift)
    qqq = walk(rng, Decimal("600.00"), n, "0.04", drift)
    vix = walk(rng, Decimal("18.00"), n, "0.02", 1 - drift)
    all_bars = bars("SPY", spy, day) + bars("QQQ", qqq, day) + bars("VIX", vix, day)
    if rng.random() < 0.3:
        for _ in range(rng.randint(1, 6)):
            all_bars.pop(rng.randrange(len(all_bars)))
    rng.shuffle(all_bars)
    calendar = []
    for _ in range(rng.randint(0, 3)):
        calendar.append(CalendarEvent(et(rng.randint(8, 15), rng.choice([0, 15, 30, 45, 3, 12]), day),
                                      "release", high_impact=rng.random() < 0.7, fomc=rng.random() < 0.2))
    plan_choice = rng.random()
    plan = None if plan_choice < 0.05 else Plan(
        plan_date=day if plan_choice > 0.1 else day - timedelta(days=1),
        vix_pivot=Decimal("18.00") + Decimal("0.01") * rng.randint(-60, 60))
    return SessionInputs(day, plan, Decimal("700.00") + Decimal("0.01") * rng.randint(-150, 150),
                         Decimal("600.00") + Decimal("0.01") * rng.randint(-150, 150), tuple(all_bars), tuple(calendar))


def key(sig: dict) -> tuple:
    legs = tuple((l["ticker"], str(Decimal(l["strike"]).normalize()), l["right"]) for l in sig["legs"])
    return (sig["evaluated_at"], sig["window"], sig["bias"], sig["decision"], sig["reason"], sig["signal_id"], legs)


def main() -> int:
    binary = sys.argv[1]
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    rng = random.Random(20261219)
    mismatches = signals = entries = 0
    for i in range(count):
        inputs = session(rng)
        payload = canonical_json(inputs)
        py = json.loads(canonical_json(decide(inputs)))
        rs = json.loads(subprocess.run([binary], input=payload, capture_output=True, text=True, check=True).stdout)
        a, b = [key(s) for s in py], [key(s) for s in rs]
        signals += len(a)
        entries += sum(1 for s in py if s["decision"] == "ENTER")
        if a != b:
            mismatches += 1
            diff = next((x, y) for x, y in zip(a + [None] * len(b), b + [None] * len(a)) if x != y)
            print(f"session {i} ({inputs.session_date}) differs: python={diff[0]} rust={diff[1]}")
    print(f"{count} sessions, {signals} signals, {entries} entries, {mismatches} sessions differ")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
