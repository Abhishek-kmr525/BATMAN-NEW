# portal/ — BATMAN dashboard

Local web portal for the BatmanGold EA. Runs on the same Mac/PC as MetaTrader 5.

- **Vault login** – 4-digit passcode on a safe-style keypad. First visit asks you to set it.
- **Dashboard** – live account and the latest backtest side by side (KPIs, daily-loss and drawdown meters, equity curves, recent trades).
- **Live Algo** – EA state, Algo Trading check, open positions, EA log, closed trades, and Pause / Resume / Close all buttons.
- **Backtest** – every MT5 Strategy Tester run of the EA, with metrics, prop-rule pass/fail, equity curve and trade list.

Live and backtest data are kept separate: the EA on a chart writes to `live/`, each tester run writes its own `results/<run_id>/` folder.

## How it works

```
MT5 chart  ── BatmanGold EA ──► Common/Files/batman/live/      (status.json, equity.csv, trades.csv)
MT5 Strategy Tester ──────────► Common/Files/batman/results/<run_id>/  (run.json, trades.csv, equity.csv)
portal (this folder) ── reads those files, writes live/command.txt for Pause/Resume/Close all
```

The Python `MetaTrader5` package is Windows-only, so on macOS the EA itself writes the data. File formats follow `docs/DATA_FORMATS.md`.

## Start

macOS: double-click `portal/start.command` (first run installs Flask into `portal/.venv`).
Or manually:

```bash
cd portal
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
./.venv/bin/python server.py
```

Open <http://127.0.0.1:8050>.

The MT5 data folder is detected automatically. If the portal says "EA not found", set it yourself:

```bash
BATMAN_DATA_DIR="/path/to/MetaQuotes/Terminal/Common/Files/batman" ./.venv/bin/python server.py
```

## Passcode

- Stored only as a salted PBKDF2 hash in `portal/.passcode.json` (git-ignored).
- 5 wrong tries → locked for 60 s, doubling each time.
- Forgot it? Stop the server, delete `portal/.passcode.json`, start again and set a new one.
- The server listens on `127.0.0.1` only, so other devices on the network cannot open it.
