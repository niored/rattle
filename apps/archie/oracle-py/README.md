# archie_rules (Python): reference oracle for the Rust engine

This is the first M1 implementation, kept as the test oracle: the production
engine is the Rust crate in `../engine/`, and `parity.py` checks the two agree.
Do not build service code on this package.

The frozen Archie morning 0DTE rules from nio's handoff, as pure functions.
Nothing here reads the clock, the network, randomness, the environment or files
(apart from the system time-zone database, used to turn UTC into US Eastern).
Python 3.12+, standard library only.

```sh
cd apps/archie/oracle-py
python3 -m unittest discover -s tests -t .    # run the tests
python3 -m archie_rules.schema                # regenerate schemas/*.schema.json
```

## What is in it

| Module | Handoff rule |
| --- | --- |
| `rules.bias` | BULLISH = VIX below the pivot and SPY and QQQ both green vs prior close; BEARISH = VIX at or above the pivot and both red; else MIXED |
| `rules.three_minute_candles` | Completed 3-minute SPY candles anchored at 9:30 ET |
| `rules.window_for` | Watch windows 9:30-9:49, 9:50-10:19, 10:20-10:50, 10:59-11:30, one check at 13:59, no new entries at or after 14:00 |
| `rules.in_news_blackout`, `rules.after_fomc_cutoff` | No entry 15 min either side of a high-impact US release; FOMC days no entries from 13:45 |
| `rules.decide` | One Signal per judged candle; the first candle that closes in the bias direction while the bias holds enters both tickers; one trade a day |
| `rules.strike` | Price at entry rounded to $1, each ticker from its own price |
| `rules.c1_wall` | First significant positive gamma wall in the trade direction, at least 0.25% away; significant = at least 10% of the largest value within 2% |
| `position.open_position`, `position.step` | BUY 2 LIMIT at ask; SELL 2 STOP-LIMIT at 50%/45%; C1 at wall or +40% (cancel 2-lot stop, SELL 1 LIMIT, re-place 1-lot stop); runner held to the close; premium at or below 50% closes everything open |
| `overnight.overnight_signal` | SVX9 > SVX30 gives LONG; otherwise SHORT if the 25-delta risk reversal rose, LONG if it fell (paper only) |
| `proposal.entry_proposals` | The ticket: contract in the OCC form Schwab uses (`SPY   261215C00702000`), BUY 2 LIMIT at the live ask, protective stop, C1 plan. nio dropped the handoff's TradingView links on 2026-12-19 |
| `contracts` | Signal, Proposal, Order and their inputs; `schemas/` holds their JSON Schemas |

## Settings that wait on nio

Every point the handoff leaves open is a `Settings` field with a placeholder,
marked unconfirmed, and recorded on every Signal. Question numbers refer to the
Milestone 0 doc's open questions.

| Setting | Question | Placeholder | Alternatives |
| --- | --- | --- | --- |
| `window_membership` | Q5 | A candle belongs to the window its close falls in | `start_inside` |
| `late_check` | Q5 | 13:59 judges the last candle completed by then (13:54-13:57) | |
| `candle_direction` | Q5 | "Closes in the trade direction" = close above (below) the candle's open | `close_vs_prior_candle` |
| `strike_rounding` | Q6 | .50 rounds up | half-even, half-down |
| `premium_basis` | Q6 | +40% and the 50% stop are judged on the bid | `mid`, `last` |
| `exit_limit_price` | Q6 | Limit on the C1 SELL 1 LIMIT and the runner exit is the bid | `mid`, `last` |
| `ticket_price_rounding` | Q6 | Stop and limit prices round half up to $0.01 | |
| `wall_reference` | Q7 | "Largest value within 2%" counts positive values only | `absolute` |
| `wall_trigger` | Q7 | C1 wall is reached when the underlying trades at or through it | |
| `blackout_edge` | Q12 | A release exactly 15 minutes away still blocks entry | `exclusive` |
| `runner_exit_time` | Q11 | 15:55 ET | any time |
| `overnight_rr_unchanged` | Q15 (new) | No position when SVX9 <= SVX30 and the risk reversal is unchanged | LONG, SHORT |

The caller also decides, until nio answers: which gamma snapshot to pass to
`c1_wall` (Q7), which calendar events are high impact and which are FOMC (Q12).

A reading that is not a setting: a confirming candle blocked by the news
blackout or the FOMC cutoff does not use up the day's trade, so the next
confirming candle in a window can still enter ("no entry" during the blackout,
not "no trade that day").

## Independent verification

`verify/` holds a second, independently written test suite from the
handoff text alone:

```sh
cd apps/archie/oracle-py && PYTHONPATH=. python3 -m unittest discover -s verify -t .

# parity with the Rust engine (300 seeded sessions)
cargo build --release --manifest-path ../engine/Cargo.toml
python3 parity.py ../engine/target/release/archie-decide 300
```

## Not in M1

- The what-if columns (exit at 15:30; 30-minute VIX check plus 15:30 exit):
  scoring, M6.
- The 30-day backtest regression: M4, once the backtest code and bars are
  available (Q9).
- Anything that fetches data, stores it, sends alerts or talks to a broker.
