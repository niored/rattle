# Archie

Archie turns The Architect's pre-market plan into a rules-based SPY + QQQ 0DTE
options system. This folder holds the production build described in the
Milestone 0 plan ("Archie production build: Milestone 0"); nio's handoff
("Archie: Architect 0DTE system handoff", Dec 19, 2026) is the spec.

| Folder | Milestone | What |
| --- | --- | --- |
| `rules/` | M1 | The frozen morning 0DTE rules and the shared contracts, as pure Python |
| `verify/` | M1 | Independent test vectors written from the handoff alone |

The rest of the service (data, plan entry, journal, Approve tap, broker
adapter for the Schwab Trader API, hosting with nio's live switch) arrives in
M2 to M8.
