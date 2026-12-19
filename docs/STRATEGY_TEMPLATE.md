# Strategy Template

Copy this into `strategies/<strategy-name>/SPEC.md` (or open a **Strategy proposal** issue) and fill every section. A strategy is implemented only after its spec is complete.

---

## Name
Short, unique name (e.g. `cvd-divergence-london`).

## Idea (one paragraph)
What market behaviour does it exploit, and why should it work?

## Symbols
List of symbols (exact MT5 names) and timeframe(s).

## Session / time filter
When it is allowed to trade (server time and time zone).

## Order-flow inputs
Which features are used (delta, CVD, volume profile, imbalance, absorption, …) and their settings.

## Entry rules
Exact, testable conditions for long and short entries.

## Exit rules
- Stop loss (points / ticks / structure-based):
- Take profit:
- Trailing / break-even rules:
- Time-based exit (e.g. close before session end):

## Position size
Fixed lot per symbol (from `PROP_FIRM_RULES.md`).

## Max trades per day
Default 3 unless stricter.

## Parameters to optimise
Name, range, step.

## Expected behaviour
Rough expectations: trades per week, win rate, average R. Used to sanity-check results.

## Notes / references
Charts, screenshots, links.
