# Roadmap

Each phase matches a **GitHub milestone**. Tasks are tracked as issues under that milestone.

## Phase 0 — Planning & setup ✅ (this phase)
- Repository structure, documentation, issue/PR templates, labels, milestones.
- GitHub Pages enabled for the landing page.

## Phase 1 — MT5 bridge & data
Goal: reliably pull historical data from the owner's MT5 terminal.
- Set up Python environment on the Windows PC (`requirements.txt`, `.env.example`).
- Connect to MT5, list symbols, read symbol properties.
- Download ticks and bars for a date range; cache in `data/`.
- Check what the broker provides per symbol: real volume or tick volume only, bid/ask/last, flags (see `ORDER_FLOW.md`).
- **Done when:** one command downloads N days of ticks for every symbol in the watchlist.

## Phase 2 — Backtest engine + prop rules
Goal: a working engine that respects prop-firm limits.
- Event loop over ticks/bars, order simulation with spread and commission.
- Prop-rule module (max trades/day, fixed lot, daily loss, max drawdown, session window).
- Results writer (`DATA_FORMATS.md`).
- One simple reference strategy to test the engine end-to-end.
- **Done when:** a backtest over a month produces a valid results file and correct rule enforcement.

## Phase 3 — Order-flow strategies
Goal: implement the owner's order-flow ideas.
- Order-flow features: delta / cumulative delta (approximate), volume at price, imbalance, absorption signals (depending on data quality).
- First strategies written from specs in `strategies/`.
- Parameter sweeps (simple grid) per symbol.
- **Done when:** at least one strategy is specified, implemented and backtested on all symbols.

## Phase 4 — Portal (dashboard & analytics)
Goal: review results in a browser.
- Runs list, equity/drawdown charts, metrics, trade table.
- Prop-rule pass/fail view.
- Per-symbol / time-of-day analytics, comparison of runs.
- Publish read-only view on GitHub Pages.
- **Done when:** every result file from Phase 2–3 can be opened and analysed in the portal.

## Phase 5 — Validation & prop readiness
Goal: confidence before trading a funded account.
- Walk-forward / out-of-sample testing.
- Cross-check selected strategies in the MT5 Strategy Tester (optional).
- Monte Carlo on trade sequences for drawdown risk.
- Forward test on a demo account.
- **Done when:** a strategy passes the prop rules on out-of-sample data and on demo.

## Later (optional)
- Trigger backtests from the portal via a local API.
- Live signal monitoring / alerts.
- Multi-account support.
