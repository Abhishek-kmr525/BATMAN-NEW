# bridge/ — MT5 connector (planned)

Runs on the owner's **Windows PC** next to the MetaTrader 5 terminal.

**Will contain:**
- Connection handling (initialize / shutdown) via the official `MetaTrader5` Python package.
- Symbol listing and symbol properties.
- Historical tick and bar download, cached into `../data/`.
- A data-quality check per symbol (real volume vs tick volume).

**Does not contain:** strategy logic or backtest logic.

See `docs/ARCHITECTURE.md` §2.2 and `docs/ROADMAP.md` Phase 1.
