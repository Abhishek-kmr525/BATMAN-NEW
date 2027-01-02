# Data Formats

Contract between `backtester/` (writer) and `portal/` (reader). Change this file first, then the code.

## 1. Folder layout for one run

```
results/
└── <run_id>/                 e.g. 2026-12-19_cvd-divergence_a1b2c3
    ├── run.json              metadata + summary metrics + prop-rule results
    ├── trades.csv            one row per trade
    └── equity.csv            equity/balance over time
```

## 2. `run.json`

```json
{
  "run_id": "2026-12-19_cvd-divergence_a1b2c3",
  "created_at": "2026-12-19T15:30:00Z",
  "strategy": { "name": "cvd-divergence", "version": "0.1", "params": { "lookback": 20 } },
  "symbols": ["EURUSD", "XAUUSD"],
  "period": { "from": "2026-01-01", "to": "2026-06-30" },
  "data_quality": { "EURUSD": "approximate", "XAUUSD": "approximate" },
  "prop_rules": { "max_trades_per_day": 3, "lot_size": { "EURUSD": 1.0 }, "max_daily_loss_pct": 5, "max_drawdown_pct": 10 },
  "metrics": {
    "net_profit": 0, "trades": 0, "win_rate": 0, "profit_factor": 0,
    "avg_r": 0, "max_drawdown_pct": 0, "avg_trades_per_day": 0
  },
  "prop_check": {
    "passed": true,
    "breaches": [ { "rule": "max_daily_loss", "date": "2026-03-04", "value": 5.3 } ],
    "profit_target_reached": false
  }
}
```

## 3. `trades.csv`

| column | type | description |
|---|---|---|
| trade_id | int | sequential id |
| symbol | string | MT5 symbol |
| side | `long`/`short` | direction |
| entry_time / exit_time | ISO 8601 UTC | timestamps |
| entry_price / exit_price | float | fill prices |
| volume | float | lots (fixed) |
| stop_loss / take_profit | float | levels at entry |
| pnl | float | net of commission/spread, account currency |
| r_multiple | float | pnl ÷ initial risk |
| exit_reason | string | `tp`, `sl`, `time`, `rule`, `signal` |
| entry_reason | string | short text from strategy |

## `prices/<symbol>.csv`

Written by a backtest only when the strategy's *Save the prices of a test for analysis* is on. Each such run replaces it. One row per 15 seconds that had a tick.

| column | description |
|---|---|
| time | server time, unix seconds, start of the 15 seconds |
| open / high / low / close | bid prices |
| spread | widest spread in the slot, in price units |

## 4. `equity.csv`

| column | description |
|---|---|
| time | ISO 8601 UTC |
| balance | closed-trade balance |
| equity | balance + open P&L |
| drawdown_pct | from peak (per drawdown type in prop rules) |

## 5. `progress/<tag>.json` (portal backtests, while they run)

Written by the EA in the Strategy Tester when `InpRunTag` is set, at most once a second. The portal deletes it after the run.

```json
{ "time": "2026-03-04T00:00:01", "trades": 12, "balance": 10150.25 }
```

`time` is the simulated server time the test has reached, `trades` the number of closed trades.

## Live folders

The EA on a gold chart writes to `live/`, the EA on a BTC chart writes the same files to `live-btc/`. Trades, positions, pause and trades per day are per chart. Balance, daily loss and the total loss stop are for the whole account.

## 6. `live/market.json` (EA to portal, every minute)

```json
{ "symbol": "XAUUSD", "digits": 2, "time": 1798400000, "tick_time": 1798399998, "gmt_offset": 7200,
  "bid": 2600.10, "ask": 2600.35, "candles": { "M5": [[1798399800, 2600.0, 2601.2, 2599.5, 2600.1]], "M15": [], "H1": [], "H4": [], "D1": [] } }
```

Times are Unix seconds of the server clock; subtract `gmt_offset` for UTC. A candle is `[time, open, high, low, close]`, oldest first, the last one still open.

## 7. `live/ai_idea.txt` (portal to EA)

One `name=value` per line: `id`, `login`, `symbol`, `side` (`buy` or `sell`), `entry`, `sl`, `tp`, `expires` (Unix seconds, UTC). Or only `cancel=1`.
The EA reads and deletes it, and reports in `status.json`: `"ai": { "id": "a1b2c3d4", "state": "waiting|traded|cancelled", "note": "why" }`.
It refuses the idea when `account.trade_mode` is not `demo` or the login or symbol differs.
