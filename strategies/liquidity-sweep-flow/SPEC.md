# Liquidity Sweep + Order Flow

**Status: research only. Not in the EA, not proven, not fit for live use.** See *Test results*.

## Idea
Stops sit just beyond old highs and lows. Price often runs through such a level, triggers them, and comes back. If the large traders were on the side of the return while that happened, the run was probably only a stop hunt, so trade the return. If they were on the side of the run, leave it alone.

## Symbols
XAUUSD. Levels and prices from MT5, 5-minute candles for the signal.

## Session / time filter
Signals 09:00–20:00 server time (UTC+2, UTC+3 in summer). Everything is closed at 22:45.

## Order-flow inputs
MT5 has no buy and sell volume for gold, so it comes from Binance's gold futures (XAUUSDT).
- **Big trade:** one aggregated trade of at least 50,000 USD. The side is the one that took the other's price.
- **Big flow:** big buying minus big selling, from the minute price first passes the level to the signal. Divided by its usual size: the standard deviation per minute over 5 days × √minutes.

## Liquidity levels
- High and low of the previous trading day.
- High and low of 01:00–09:00 (Asia) and 09:00–15:00 (London), used for the rest of that day.
- Swing highs and lows: highest or lowest of 4 candles on each side. On M15 valid for 1 day, on H1 for 4 days.

Each level is used once, the first time price passes it.

## Entry rules
Short (long is the mirror image):
1. Price trades above a liquidity level.
2. Within about 60 minutes an M5 candle closes back below it.
3. Big flow since the level broke is negative: the large traders sold.
4. Sell at the market when that candle closes.

One trade at a time.

## Exit rules
- **Stop loss:** beyond the extreme of the sweep by 0.1 × ATR (average of 56 M15 candles). At least 0.5 × ATR away; skip the trade when it is more than 4 × ATR.
- **Take profit:** 2 × the stop distance.
- **Time:** after 4 hours, or at 22:45.

## Position size
By risk. 0.25% of the balance per trade is the most this history supports: at 0.5% the drawdown was 11.2%, above the 10% limit.

## Max trades per day
3.

## Parameters to optimise
None for now. The rule was chosen on the data below; tuning it more would only fit the past better.

## Test results
Gold, 1 Jan – 25 Dec 2026, MT5 prices, after spread, 7 USD per lot commission and slippage. R = the amount risked on one trade. Our own simulator, not MT5.

| | Trades | Won | Average | Total | Profit factor | Largest drawdown |
|---|---|---|---|---|---|---|
| **This rule** | 468 | 38% | +0.09 R | +41 R | 1.14 | 23 R |
| Sweep without order flow | 727 | 33% | −0.05 R | −37 R | 0.92 | 88 R |
| Sweep with flow against us | 510 | 34% | −0.07 R | −35 R | 0.90 | 55 R |
| This rule, Jan – Aug | 316 | 40% | +0.14 R | +43 R | 1.23 | 16 R |
| This rule, Sep – Dec | 152 | 35% | −0.01 R | −2 R | 0.98 | 17 R |

- The profit came from January to May. June to December together lost about 10 R.
- The average is uncertain: −0.04 to +0.22 R (95% range), so zero is possible.
- The rule was picked after comparing about 6,550 combinations on this gold data and on PAXG gold-token futures (Apr – Dec 2025). Those results therefore look better than they should.

Check on markets not used for choosing it, same rule without the daily limit:

| | Trades with flow | Average | Without flow filter |
|---|---|---|---|
| PAXG spot gold token, Jan 2021 – Mar 2025 (big trade = 5,000 USD) | 608 | −0.10 R | −0.06 R |
| Silver futures, 2026 | 476 | 0.00 R | −0.03 R |
| Platinum futures, 2026 | 18 | too few | 0.00 R |

**It did not pass.** PAXG spot is a thin market, where costs weigh more and the flow may say little about gold, so this does not rule the idea out either.

## What would prove it
New gold data that nobody has looked at: log the signals live without trading, unchanged, for about 3 months (roughly 100 trades), then compare with the table. Only then the EA, on a demo account.

## Notes
- Binance's data terms allow personal trading with own funds and forbid trading funds of third parties. Check this before any prop-firm use.
- The portal's order flow page reads 1-minute totals, which do not show big trades. A live version needs the single trades.
