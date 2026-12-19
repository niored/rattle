# Archie

Archie turns The Architect's pre-market plan into a rules-based SPY + QQQ 0DTE
options system. This folder holds the production build described in the
Milestone 0 plan ("Archie production build: Milestone 0"); nio's handoff
("Archie: Architect 0DTE system handoff", Dec 19, 2026) is the spec.

| Folder | Milestone | What |
| --- | --- | --- |
| `engine/` | M1 | The rules engine and shared contracts in Rust (crate `archie-rules`, CLI `archie-decide`). Pure functions, written to port to Rattle |
| `oracle-py/` | M1 | The first Python implementation, its tests, an independent test suite (`verify/`) and `parity.py`; kept only as the oracle the Rust engine is checked against |

Stack (nio, Dec 19): Rust for the service, with a Rattle port of the rules
engine once the Rattle compiler is built. Broker and option quotes: Schwab
Trader API. Bars, gamma, SVX, risk reversal and the economic calendar: Skylit.

## Status of M1 in Rust

- `engine/` builds with no warnings and matches the Python reference on 300
  seeded sessions (11,366 signals, 108 entries, 0 differences) for time,
  window, bias, decision, reason, signal id and legs.
- Still to do: port the 68 rule tests and the position/proposal checks to Rust
  unit tests, and extend `parity.py` to the position rules (`position::step`)
  and proposals. Until then the parity run is the Rust engine's acceptance test.

```sh
cd apps/archie
cargo build --release --manifest-path engine/Cargo.toml
cd oracle-py && python3 parity.py ../engine/target/release/archie-decide 300
```
