# Gold Scalper

Adapted from an MT5 EA supplied by the owner ("STEEV-style XAU scalper", v2.00, itself a reconstruction from public descriptions). Code: `Scalper…` functions in `mt5/Experts/BatmanGold.mq5`, entry rule **Gold Scalper**.

## Idea
When gold makes a strong candle in the direction of the short-term trend, join it with several very small entries while price keeps going, and close them all together.

## Symbols
XAUUSD, M1 candles, trend from M5.

## Session / time filter
The original has none. The EA's own applies: entries 09:00–20:00 server time, everything closed on Friday at 21:00.

## Order-flow inputs
None. Uses candles, spread, EMA and ATR.

## Entry rules
- **Trend (M5, closed candles):** up when close > EMA 9 > EMA 21 and close > previous close. Down is the mirror image.
- **Signal (last closed M1 candle):** with the trend, body ≥ 0.55 × ATR 14, high-low ≥ 0.75 × ATR, and it closes beyond the high (low) of the candle before it.
- **First entry:** on a signal, when nothing is open and the spread is ≤ 0.12 × ATR. One basket per signal candle.
- **More entries:** a signal in the same direction, ≥ 15 s after the last entry, and price ≥ 0.20 × ATR further in our favour. At most 8 entries. Never adds to a losing move.

## Exit rules
The whole basket closes on the first of these (percentages are of the *active* capital, half the balance):
- Profit reaches 1.0%.
- Loss reaches 1.5%.
- Profit was ≥ 0.6% and has fallen 0.3% from its best.
- 30 minutes since the first entry.
- The M5 trend turns against it.

## Risk management
- Every order has a stop at the broker, 5 × ATR away, so it is protected when the EA or the server is down.
- An entry is only sent when **all stops of the basket together** lose no more than the basket stop: 1.5% of active capital, 0.75% of the balance. Fast markets can still fill a stop at a worse price.
- The same total must also fit in what is left of the day's 3% and the total 8% EA stops. The firm's limits are 5% and 10%.
- When not even the smallest trade fits above the total stop, the EA stops completely and says so.
- After one of its stops is hit, a basket gets no more entries.
- After a refused order the EA waits, so it cannot flood the broker.

## Position size
Margin of 1% of active capital per entry, 8% per basket, at most 2 lots in total. When that is below the broker's smallest lot, the smallest lot is used if it fits the limits above.

## Max trades per day
20 baskets (a basket counts as one trade). The daily stop usually ends a bad day earlier.

## Parameters to optimise
Signal candle size, add distance, basket stop and target, giveback, minutes. Judge on at least a full year, and confirm on months that were not used for tuning.

## Expected behaviour
First one-year test (28 Dec 2025 – 27 Dec 2026, 10,000, 1:100, settings as shipped): it lost 8% in three weeks and stopped. 1,098 trades, 49% won, average win 4.55 against average loss 5.90. **Not fit for live use.** Spread and commission weigh heavily on such short trades, so test with *Every tick based on real ticks*.

## Differences from the supplied EA
- New: broker stops, the shared risk limit, the daily and total loss stops, session hours, Friday close, baskets per day.
- One basket per signal candle. The original could reopen seconds after closing, on the same candle.
- The basket is read from the open positions, so a restart does not close it. The original lost its start time and closed at once.
- Signals are judged once per closed candle instead of on every tick; the result is the same and the test is much faster.
