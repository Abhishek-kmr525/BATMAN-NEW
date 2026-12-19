# Order Flow in This Project

## 1. What we mean by order flow

Order-flow trading looks at **who is aggressive** (buyers lifting the ask vs sellers hitting the bid) and **where volume trades**, instead of only price patterns. Common concepts:

| Concept | Meaning |
|---|---|
| **Delta** | Buy volume − sell volume in a bar or period |
| **Cumulative delta (CVD)** | Running sum of delta over the session |
| **Volume profile / volume at price** | How much volume traded at each price level |
| **POC / value area** | Price with highest volume / range holding ~70% of volume |
| **Imbalance** | One side much stronger than the other at a price level |
| **Absorption** | Heavy aggression that fails to move price (passive side absorbing) |
| **Footprint** | Bid × ask volume per price inside each bar |

## 2. Data limits in MT5 (important)

What we can compute depends on **what the broker sends through MT5**:

| Symbol type | Typical data in MT5 | Order-flow quality |
|---|---|---|
| Exchange-traded (futures, stocks) on some brokers | Real volume, last price, trade flags (buy/sell) | **Good** — real delta/footprint possible |
| Forex / CFDs | Bid/ask ticks, **tick volume only** (no real traded volume) | **Approximate** — delta must be estimated (e.g. tick-rule: uptick = buy, downtick = sell) |

- MT5 Depth of Market (order book) history is **not** stored, so historical DOM-based strategies are not possible unless we record it ourselves going forward.
- Phase 1 must check, per symbol, which fields are present (`volume_real`, `last`, `flags`) and document the result in `OPEN_QUESTIONS.md`.

## 3. Approach

1. Detect data quality per symbol.
2. Use real buy/sell volume where available.
3. Otherwise use a documented approximation (tick rule on bid/ask changes) and label results as **approximate order flow** in the portal.
4. Keep feature calculations in one shared module so all strategies use the same definitions.
