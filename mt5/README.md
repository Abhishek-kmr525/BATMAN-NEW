# mt5/ — Expert Advisor

`Experts/BatmanGold.mq5` — version 1 EA for XAUUSD (M15 EMA 20/50 crossover, ATR stop, 2R target) with prop-firm guards. The *Entry rule* input switches it to [Little Rizzy](../strategies/little-rizzy/SPEC.md) or [Gold Scalper](../strategies/gold-scalper/SPEC.md). Its job in v1 is to prove the pipeline end to end; the strategy is a placeholder.

## Install (macOS or Windows)

1. MT5 → **File → Open Data Folder** → `MQL5/Experts/` → copy `BatmanGold.mq5` there.
2. MT5 → **Tools → MetaQuotes Language Editor** (F4) → open the file → **Compile** (F7). Expect `0 errors`.
3. In MT5 Navigator → Expert Advisors → right-click → Refresh.

## Run live (FTMO trial)

1. Open an **XAUUSD M15** chart (use FTMO's exact symbol name).
2. Drag **BatmanGold** onto the chart → *Common* tab: tick **Allow Algo Trading** → *Inputs*: set *Initial account balance* to your FTMO account size → OK.
3. Toolbar **Algo Trading** button must be green.
4. Keep the computer awake and MT5 open.

## Gold and BTC at the same time

Open a second chart with the broker's BTC symbol (for example `BTCUSD`, M15) and put **BatmanGold** on it too. The name must start with `BTCUSD` or `XBTUSD`, or the symbol's currencies must be BTC and USD. Not every broker has it: the MetaQuotes demo server does not. Each chart has its own tab on the portal's Live page, its own pause and its own number of trades per day. The daily and total loss limits count the whole account, for both charts together. BTC opens trades only on a demo account. The weekend and session rules are the same as for gold. The entry rules were made for gold, so backtest BTC before you trust them.

## Run a backtest

**View → Strategy Tester** → Expert `BatmanGold`, symbol XAUUSD, any timeframe, *Every tick based on real ticks*, deposit = account size → Start. The run appears on the portal's Backtest page by itself when it finishes. Live trading on the chart is not affected.

You can also start runs from the portal (Backtest → New backtest); see `portal/README.md`.

The *Signal timeframe* input defaults to *Current*, so signals follow the chart or tester timeframe (attach it to an M15 chart for M15 trading).

## Guards

| Guard | Default | Effect |
|---|---|---|
| Max trades/day | 3 | no new entries after that |
| EA daily stop | 3% of initial balance | closes everything, no trades until next server day |
| EA max stop | 8% of initial balance | closes everything, EA stays stopped (reset from portal) |
| Max risk per trade | 1% | trade skipped if its stop would lose more |
| Session | 09–20 server time | no new entries outside |
| Friday close | 21:00 server time | closes everything before the weekend |

Firm limits (5% daily / 10% total / 10% target) are only used for the backtest pass/fail report.
