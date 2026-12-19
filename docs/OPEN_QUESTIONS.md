# Open Questions

Decisions needed from the project owner. Update this file when a question is answered (move it to **Decided** with the date).

## Pending

| # | Question | Why it matters | Blocks |
|---|---|---|---|
| 1 | Which **symbols** are in the watchlist (exact MT5 names)? | Data download, strategy scope | Phase 1 |
| 2 | Which **broker** is MT5 connected to? Does it provide real volume for these symbols? | Order-flow quality (see `ORDER_FLOW.md`) | Phase 1, 3 |
| 3 | Which **prop firm** and account size are targeted? | Fills `PROP_FIRM_RULES.md` values | Phase 2 |
| 4 | Fixed **lot size** per symbol? | Position sizing in backtests | Phase 2 |
| 5 | How much **history** to backtest (months/years)? | Download size, test validity | Phase 1 |
| 6 | First **order-flow strategy** idea(s)? | Phase 3 starting point | Phase 3 |
| 7 | Portal: local only, or also **hosted** (GitHub Pages / other)? Is it OK for results to be public? (repo is public) | Hosting and privacy | Phase 4 |
| 8 | Should the portal **trigger** backtests (needs local API on the PC) or only show results? | Architecture scope | Phase 4 |
| 9 | Use MT5 **Strategy Tester** (MQL5) for validation too? | Extra work in Phase 5 | Phase 5 |
| 10 | Should the repository stay **public**? | Strategy privacy | Now |

## Decided

| Date | Decision |
|---|---|
| 2026-12-19 | Backtests use the owner's local MetaTrader 5 installation as the data source. |
| 2026-12-19 | Target is a prop-firm account: 2–3 trades per day, fixed volume. |
| 2026-12-19 | All code comments and docs are in English. |
| 2026-12-19 | Web portal holds dashboard and analytics. |
