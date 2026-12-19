# Architecture

## 1. Overview

```
┌──────────────────────── Owner's Windows PC ─────────────────────────┐
│                                                                     │
│   ┌──────────────┐     ┌──────────────┐     ┌───────────────────┐   │
│   │ MetaTrader 5 │◄───►│   bridge/    │────►│   backtester/     │   │
│   │  terminal    │     │ MT5 connector│     │ engine + prop     │   │
│   │ (broker data)│     │ (Python)     │     │ rules + strategies│   │
│   └──────────────┘     └──────────────┘     └─────────┬─────────┘   │
│                                                       │ writes      │
│                                                       ▼             │
│                                              ┌─────────────────┐    │
│                                              │    results/     │    │
│                                              │ JSON + CSV      │    │
│                                              └────────┬────────┘    │
└───────────────────────────────────────────────────────┼─────────────┘
                                                        │ reads
                                                        ▼
                                              ┌─────────────────┐
                                              │    portal/      │
                                              │ dashboard &     │
                                              │ analytics (web) │
                                              └─────────────────┘
```

## 2. Components

### 2.1 MetaTrader 5 terminal (existing)
- Already installed on the owner's PC and logged in to the broker.
- Source of all historical data (ticks and bars) for the configured symbols.
- Must be **running** while the bridge is used.

### 2.2 `bridge/` — MT5 connector
- Python module using the official `MetaTrader5` package (`pip install MetaTrader5`).
- Responsibilities:
  - Initialize / shut down the connection to the terminal.
  - List available symbols and their properties (tick size, contract size, volume step).
  - Fetch historical **ticks** (`copy_ticks_range`) and **bars** (`copy_rates_range`).
  - Cache downloaded data in `data/` (e.g. Parquet/CSV per symbol per day) to avoid re-downloading.
- Credentials (login, server) come from a local `.env` file, never from the repo.
- **Windows only.** It will not run on Linux/macOS or in cloud CI.

### 2.3 `backtester/` — engine
- Replays cached tick/bar data in time order.
- Calls the active strategy on each event, gets signals (enter long/short, exit).
- Simulates fills with spread, commission and optional slippage.
- Enforces **prop-firm rules** before every order (see `PROP_FIRM_RULES.md`):
  - max trades per day, fixed lot size, daily loss limit, max total drawdown, trading-session window.
- Writes trades and metrics to `results/` in the format defined in `DATA_FORMATS.md`.

### 2.4 `strategies/`
- One strategy per file or folder, each with a written spec based on `STRATEGY_TEMPLATE.md`.
- A strategy only receives market data and returns signals. It does **not** size positions or check risk; the engine does that.

### 2.5 `portal/` — dashboard and analytics
- Reads result files and shows:
  - List of backtest runs (strategy, symbols, period, parameters).
  - Equity curve and drawdown chart.
  - Key metrics: net P&L, win rate, profit factor, average R, max drawdown, trades/day.
  - **Prop-rule check**: pass/fail per rule, days that breached limits.
  - Per-symbol and per-weekday/hour breakdown.
  - Trade list with entry/exit and reason.
- Phase 1: static web app opened locally or published on GitHub Pages (read-only, with sample/published results).
- Later (optional): a small local API on the PC so the portal can **trigger** backtests from the browser.

## 3. Alternative considered: MT5 Strategy Tester

MT5 has its own Strategy Tester for Expert Advisors written in MQL5. It is accurate and uses the broker's real tick history, but:
- strategies must be written in MQL5,
- automation from outside is limited (config `.ini` files, command line),
- results come as HTML/XML reports that need parsing.

**Decision for now:** use the Python bridge + custom engine for flexibility. Keep the Strategy Tester as an option to **validate** promising strategies later (cross-check results). See `OPEN_QUESTIONS.md`.

## 4. Security

- `.env` holds MT5 login/server/password, and is git-ignored.
- `data/` and `results/` are git-ignored (large, possibly broker-specific). Only small anonymized samples go in `results/samples/`.
- The portal must never expose credentials, even when hosted.
