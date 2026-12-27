# Little Rizzy

Ported from a TradingView (Pine v5) strategy script supplied by the owner. Code: `RizzySignal` in `mt5/Experts/BatmanGold.mq5`, entry rule **Little Rizzy**.

## Idea
After a pullback, price closing back across the Bollinger middle line should travel about as far as the last swing did.

## Symbols
XAUUSD, M15 to start with. Works on any symbol and timeframe.

## Session / time filter
The script has none. The EA's own applies: 09:00–20:00 server time, everything closed on Friday at 21:00.

## Order-flow inputs
None. Uses closes, highs and lows only.

## Entry rules
Checked once, when a bar closes, and only while no position is open. The order goes in at the open of the next bar.

- Middle line = 20-bar simple average of closes.
- Swing high / low = the newest bar whose high / low stands out from 5 bars on each side. It is known only 5 bars later.
- Swing size = distance between the newest swing high and the newest swing low.
- **Buy:** close crosses above the middle line on a bar that closed up.
- **Sell:** close crosses below the middle line on a bar that closed down.
- Skipped when the stop is further away than the swing size.

## Exit rules
- Stop loss: last swing low (buy) or last swing high (sell).
- Full target: swing size from the signal bar's close, or stop distance × ratio when *Target from risk:reward* is on.
- Take profit: 50% of the way to the full target (*Early exit*). The whole position closes there.
- Trailing / break-even: none.

## Position size
0.5% risk per trade. The stop distance differs a lot between trades, so with a fixed lot the 1% risk guard would skip many of them.

## Max trades per day
3 (EA guard).

## Parameters to optimise
Middle line period, swing bars, early exit %, risk:reward ratio.

## Expected behaviour
Not known yet; no backtest has been run.
With the default settings the exit is at half the swing while the stop may be a full swing away, so the win rate has to be high to make money.

## Differences from the TradingView script
- The EA's guards (trades per day, daily stop, risk per trade, session, Friday close) also apply, so there are fewer trades.
- Stop and target are active from the moment of entry. The script places them only when the entry bar closes.
- A trade is skipped when price is already beyond its stop or target at entry.
- The outer Bollinger bands are only drawn in the script and never affect a trade, so they are not in the EA. Chart boxes, labels and the webhook alert are left out too.
