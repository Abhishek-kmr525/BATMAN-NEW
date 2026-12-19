# BATMAN-NEW — Order-Flow Backtesting Portal

A web portal for designing **order-flow based trading strategies**, **backtesting them on MetaTrader 5 (MT5)**, and reviewing the results in a dashboard with analytics.

The long-term goal is to pass and trade a **prop-firm account**: a small number of trades per day (2–3), **fixed position size**, and strict risk rules. Every part of this project is built around that goal.

> **Status:** Planning / setup. The repository holds documentation and folder structure only. No application code has been written yet.
>
> **Live page (GitHub Pages):** https://abhishek-kmr525.github.io/BATMAN-NEW/

---

## 1. What this project does

1. **Define a strategy.** The owner describes an order-flow strategy for one or more symbols, using the template in [`docs/STRATEGY_TEMPLATE.md`](docs/STRATEGY_TEMPLATE.md).
2. **Backtest it on MT5.** A local component on the owner's Windows PC connects to the installed MetaTrader 5 terminal, pulls historical data (ticks/bars) and runs the backtest.
3. **Apply prop-firm rules.** The backtest enforces the rules in [`docs/PROP_FIRM_RULES.md`](docs/PROP_FIRM_RULES.md): max trades per day, fixed lot size, daily loss limit, max drawdown.
4. **Store results.** Trades and metrics are saved in a standard format ([`docs/DATA_FORMATS.md`](docs/DATA_FORMATS.md)).
5. **Review in the portal.** The web portal shows a dashboard: equity curve, win rate, drawdown, per-symbol and per-strategy analytics, and a pass/fail view against the prop rules.

## 2. Key constraint: MT5 runs on the owner's computer

MetaTrader 5 is installed on the owner's Windows machine. The official `MetaTrader5` Python package works **only on Windows** and **only with a running MT5 terminal on the same machine**.

So the system is split into two parts:

| Part | Where it runs | What it does |
|---|---|---|
| **Bridge + Backtester** (`bridge/`, `backtester/`) | Owner's Windows PC, next to MT5 | Connects to MT5, fetches data, runs backtests, writes results |
| **Portal** (`portal/`) | Locally in a browser, or hosted (e.g. GitHub Pages for a read-only view) | Dashboard and analytics on top of the results |

Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## 3. Repository structure

```
BATMAN-NEW/
├── README.md               ← you are here
├── CONTRIBUTING.md         ← how to work in this repo (branches, PRs, comments)
├── index.html              ← current GitHub Pages landing page
├── docs/
│   ├── ARCHITECTURE.md     ← components, data flow, MT5 integration
│   ├── ROADMAP.md          ← phases and milestones
│   ├── PROP_FIRM_RULES.md  ← risk rules every backtest must enforce
│   ├── STRATEGY_TEMPLATE.md← how to write down a strategy
│   ├── ORDER_FLOW.md       ← what "order flow" means here and data limits in MT5
│   ├── DATA_FORMATS.md     ← result files exchanged between backtester and portal
│   └── OPEN_QUESTIONS.md   ← decisions still pending from the owner
├── bridge/                 ← (planned) MT5 connector, runs on Windows
├── backtester/             ← (planned) backtest engine + prop-rule enforcement
├── strategies/             ← (planned) one file/folder per strategy
├── portal/                 ← (planned) web dashboard and analytics
├── data/                   ← local market data cache (git-ignored)
├── results/                ← backtest outputs (git-ignored except samples)
└── .github/                ← issue templates, PR template
```

Each planned folder has its own `README.md` describing exactly what belongs there.

## 4. Where to start (for a new contributor)

1. Read this file, then [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/ROADMAP.md`](docs/ROADMAP.md).
2. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) for branch, commit and code-comment rules.
3. Check [`docs/OPEN_QUESTIONS.md`](docs/OPEN_QUESTIONS.md). Some work is blocked on the owner's decisions.
4. Pick an issue from the current milestone on the **Issues** tab.

## 5. Tech stack (proposed, not final)

| Area | Proposal | Why |
|---|---|---|
| MT5 connection | Python 3.11+ with the official `MetaTrader5` package | Official, simple, gives ticks and bars |
| Backtest engine | Python (pandas / numpy), custom event loop | Order-flow logic needs tick-level control |
| Results storage | JSON + CSV files in `results/` (SQLite later if needed) | Simple, portable, easy for the portal to read |
| Portal | Static HTML/JS dashboard first (charts library), optional small local API later | Works offline and on GitHub Pages |

Final choices are tracked in [`docs/OPEN_QUESTIONS.md`](docs/OPEN_QUESTIONS.md).

## 6. Ground rules

- **All code comments, docs and commit messages are in English.**
- Every function and module gets a clear comment explaining *what* and *why*.
- No broker passwords, account numbers or API keys in the repo, ever. Use a local `.env` file (git-ignored).
- Backtests must always run with prop-firm rules on unless explicitly disabled for research.

## 7. Disclaimer

This is a personal research tool. Backtest results do not guarantee future performance.
