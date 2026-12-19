# Prop-Firm Rules

The project's end goal is trading a **prop-firm (funded) account**. Every backtest must simulate these rules so results reflect what is actually allowed.

Values marked **TBD** depend on the specific prop firm and account size. The owner fills them in (see `OPEN_QUESTIONS.md`). All values must live in a config file, not hard-coded.

## 1. Trading style (decided)

| Rule | Value |
|---|---|
| Trades per day | **2–3 maximum** (configurable; default 3) |
| Position size | **Fixed volume** per trade (same lot size every trade) |
| Style | Intraday, selective, high-quality setups only |

## 2. Risk limits (TBD per prop firm)

| Rule | Typical range | Value |
|---|---|---|
| Account size | 10k – 200k | TBD |
| Fixed lot size per symbol | — | TBD |
| Max daily loss | 4–5% of start-of-day balance/equity | TBD |
| Max total drawdown | 8–10% (static or trailing) | TBD |
| Drawdown type | static / trailing / end-of-day trailing | TBD |
| Profit target (challenge) | 8–10% | TBD |
| Minimum trading days | 0–5 | TBD |
| Allowed sessions / hours | e.g. London + New York | TBD |
| News trading allowed? | yes / no / restricted window | TBD |
| Hold over weekend / overnight? | yes / no | TBD |
| Stop loss required on every trade? | usually yes | TBD |

## 3. How the backtester must apply the rules

1. **Before each entry:** reject the signal if
   - today's trade count has reached the max,
   - the daily loss limit is already hit,
   - total drawdown limit is hit (stop the whole run as **FAILED**),
   - the time is outside allowed sessions / inside a news blackout.
2. **Every trade** uses the fixed lot size for that symbol and must have a stop loss.
3. **Daily reset** at the prop firm's day boundary (time zone TBD; often broker server midnight).
4. **Report** per run: pass/fail for each rule, the day and trade that breached it, and whether the profit target was reached.
