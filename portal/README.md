# portal/ — BATMAN dashboard

Local web portal for the BatmanGold EA. Runs on the same Mac/PC as MetaTrader 5.

- **Vault login** – 4-digit passcode on a safe-style keypad. First visit asks you to set it.
- **Home** – says in plain words what live trading and the backtest are doing right now and how the latest backtest ended, then the account, what happened lately, equity curves and recent trades. The live state and the % of a running backtest also show in the menu on every page.
- **Live** – EA state, Algo Trading check, open positions, EA log, closed trades, and Pause / Resume / Close all buttons.
- **Accounts** – the MT5 accounts: which one is in use, add one with login, password and server, and switch between them. On the Linux server only.
- **Strategies** – save, edit, duplicate and delete strategies, and start a backtest from any of them.
- **Backtest** – every MT5 Strategy Tester run of the EA, with metrics, prop-rule pass/fail, equity curve and trade list.
- **Order flow** – how much gold was bought and sold in the last minutes and hours, with the price. For watching only.
- **News** – this week's big US events with a countdown, and gold and US dollar headlines. The next big event also shows on the home page, and in the menu one hour before it.
- **AI** – ChatGPT or Gemini looks at prices and news and gives a gold trade idea with entry, stop-loss and take-profit.

Live and backtest data are kept separate: the EA on a gold chart writes to `live/` and on a BTC chart to `live-btc/` (the two tabs of the Live page), each tester run writes its own `results/<run_id>/` folder.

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

Servers (AWS): see [`deploy/linux/README.md`](../deploy/linux/README.md) for Ubuntu and [`deploy/windows/README.md`](../deploy/windows/README.md) for Windows.

Open <http://127.0.0.1:8050>.

The MT5 data folder is detected automatically. If the portal says "EA not found", set it yourself:

```bash
BATMAN_DATA_DIR="/path/to/MetaQuotes/Terminal/Common/Files/batman" ./.venv/bin/python server.py
```

## MT5 accounts

MT5 uses one account at a time. **Add and switch** or **Switch to this** closes MT5, signs in and opens it again, in about a minute. `accounts.py` explains the steps.

- It waits for nothing: with an open trade, a waiting AI idea or a running backtest the switch is refused.
- The password goes to MT5 through a temporary file that only the server's user can read and that is deleted right after the sign-in. MT5 keeps it in its own encrypted database, so switching back needs no password. The portal saves only login, server, name, type and last balance (`accounts.json` in the store folder).
- If the broker refuses the login, or the account holds real money, MT5 goes back to the account before. The EA itself also opens no trades on a real-money account.
- Each account has its own live trades and equity curve. Those of the other accounts wait in `live/accounts/<login>/`.
- MT5 must know the broker before it can find a server by its name. If a right server name is not found, search for the broker once in MT5: **File → Open an Account**. No login is needed for that.
- MT5 can switch Algo Trading off when the account changes. The page says so when the EA reports it.

## Strategies

A strategy is a named set of BatmanGold inputs (entry rule, stop and target, position size, guards, session) with the symbol and timeframes it is meant for. The EA has three entry rules: **EMA crossover**, **Little Rizzy** ([rules](../strategies/little-rizzy/SPEC.md)) and **Gold Scalper** ([rules](../strategies/gold-scalper/SPEC.md)). A different entry idea needs new EA code.

- **Start backtest** opens the Backtest page with the strategy, symbol and timeframes filled in. Check the dates and press **Run backtest**.
- Changing the symbol, timeframes or a setting raises the version (v1, v2, …). Each result keeps the name, version and settings it was run with, also after the strategy is edited or deleted.
- Starting a strategy here only starts a backtest. It does **not** change the EA on a live chart.
- Saved in `portal/store/` (git-ignored, so your settings stay on this computer). Back this folder up to keep them. `BATMAN_STORE_DIR` moves it elsewhere.

Tests: `cd portal && ./.venv/bin/python -m unittest discover tests`

## News

`news.py` reads these sources in the background. All are free and need no account or key.

| Source | What | Read every |
|---|---|---|
| Forex Factory weekly export | US events: high and medium impact, bank holidays, with forecast and previous value | hour |
| investingLive RSS | headlines, kept only when they are about gold or the US dollar | 5 min |
| Federal Reserve RSS | monetary policy press releases | 15 min |

- The News page shows when the news was last read. **Refresh now** reads all sources at once, but a source only 30 seconds after the last try, and Forex Factory only after 5 minutes because it limits downloads.
- The export has no result ("actual") of an event, and holds the current week only.
- When a source does not answer, the last good news stays, and the News page marks that source red.
- The content belongs to its owners and is for personal use: keep the portal behind its passcode and do not republish it.
- News is only shown, and read by the AI research. It does **not** change the EA's own signals.

Other parts of the portal read it with `NEWS.public()` in `server.py`, pages with `GET /api/news` (login needed). Times are Unix seconds:

```
{"events":    [{"at", "day", "title", "impact": "high|medium|holiday", "forecast", "previous"}],   oldest first
 "headlines": [{"at", "title", "url", "source", "topic": "gold|usd"}],                             newest first
 "sources":   [{"key": "calendar|investinglive|fed", "name", "ok_at", "late"}]}
```

## Order flow

`flow.py` shows who was in a hurry: buyers who took the seller's price, or sellers who took the buyer's. MT5 has no such numbers for XAUUSD, so they come from Binance's gold futures (`XAUUSDT`), whose price moves closely with XAUUSD. They are not the broker's or COMEX's volume.

- Free, no account or key: public 1-minute candles, which hold the total and the bought volume. The last 4 hours are there as soon as the page opens.
- Read only while the page is open, at most every 5 seconds. After a failed read it waits 30 seconds, and 15 minutes when Binance refuses (some countries are not allowed, or too many requests).
- It places no trades and does not change the EA. In a one-year study it did not predict where gold goes next.
- For personal use: keep the portal behind its passcode and do not republish the numbers. Binance's terms for its data files allow trading with your own money only, so check them before any use on a funded account.

The page reads `GET /api/flow` (login needed). Times are Unix seconds, volumes ounces:

```
{"minutes": [{"at", "price", "bought", "sold"}],   oldest first, the last one is still running
 "ok_at", "late", "problem": null | "refused" | "no_answer"}
```

## AI research

`ai.py` sends candles (M15 to D1), headlines and coming events to an AI service and gets back buy, sell or wait with entry, stop-loss and take-profit.

- **Keys:** typed on the AI page, one per job. *Trade research* is needed; *News reading* is optional and sums up the news first. Each job can use its own service, key and model. A new key is tried before it is saved, and its first letters pick the service. If only News reading gets a key, Trade research uses it too. Keys are kept in `ai.json` in the store folder (readable by this user only; on Windows the rights of that folder decide) and are never sent to the page.
- **Cost (checked December 2026):** OpenAI has no free plan for these models: it needs at least $5 credit, and one research with GPT-6 Luna costs well under 1 cent. Gemini Flash models are free, about 20 requests a day (Flash-Lite 500), but on the free plan Google may use what is sent.
- **API limit bars:** neither service tells a normal key how much is left, so the portal counts what it uses itself. Gemini: requests per model since midnight in California, against the measured free limit until Google names the real one in an error. OpenAI: tokens times price, against the credit you type in. Use of the same key elsewhere is not seen.
- **When:** with the button, or every 1, 2 or 4 hours inside the EA's trading hours. At most 24 in 24 hours. It needs the EA on a live chart, because the prices come from there.
- **Checks:** an idea with a wrong, too near or too far stop, target or entry is shown but never traded.
- **Result:** each idea is followed on real M5 prices, also when it was not traded, so you can see how good the ideas are first. If one candle holds both stop and target, it counts as the stop. Spread is not included.

**Automatic trading** is off until you switch it on, and works on a **demo account** only; the EA checks that too. It is tied to that account and switches off when another one is connected. MT5 also calls most prop-firm challenge accounts "demo", so look at the account number first. The EA waits for the entry price and then trades with its own lot size and guards (risk per trade, trades per day, daily and total stop, trading hours, one position). Its normal entry rule keeps running beside it. Waiting ideas are dropped when MT5 restarts.

## Backtests

Every backtest runs in MT5's own Strategy Tester on MT5's own history (the broker you are logged in to). There are two ways to start one, and both end up on the **Backtest** page by themselves: the run list refreshes every 3 s, and a new run is selected automatically.

**From the portal:** Backtest → **New backtest**
1. Strategy, then symbol (default `XAUUSD`; use your broker's exact name, e.g. with a suffix).
2. One or more timeframes (M1 … D1). Each one becomes its own run, and they run one after another.
3. From / To dates (default: the last year up to today), and under **More settings** the price model (default *Every tick based on real ticks*; *1-minute OHLC* is much faster), deposit and leverage.
4. **Run backtest**. The **Progress** box moves above the form and shows each step of the running job (request received, close MT5, load prices, test, save) and its time, with the % tested, the simulated date, trades so far and the time left. Runs that wait are listed below it in the order they will run. The **×** of a row removes a finished or waiting run from the list and stops a running one; saved results stay under **Results**. When a run is done, *view result →* opens it.

The portal writes a tester `.ini` and starts `terminal64.exe /config:<ini>` (through MT5's wine on macOS), with `ShutdownTerminal=1`. MT5 allows only one copy at a time, so **MT5 must be closed** for a portal run. Either close it yourself, or tick **Close MT5 during the run and reopen it after**. If MT5 is open and the box is not ticked, the portal asks first. On the Linux server MT5 is always open, so there every run closes and reopens it without the box. A live EA on a chart stops while MT5 is closed.

The % comes from the EA, which writes `progress/<tag>.json` during a portal run. An EA compiled before this was added still runs, but shows no %: copy the new `BatmanGold.mq5` into MT5 and compile it.

**From MT5:** View → Strategy Tester → Expert *BatmanGold*, any symbol / timeframe / dates → Start. Nothing else is needed.

The EA's signal timeframe defaults to *Current*, so it follows the chart or tester timeframe. Each `run.json` records `timeframe`, the date range, the server and, for portal runs, a `tag` that links it to the job.

The tester syncs history with the broker before each run. If MT5 cannot log in (expired demo or wrong password), it waits about 8 minutes and then tests on the history already on this Mac, which may stop months before today. Log in to a working account to test right up to today.

Settings (env vars): `BATMAN_MT5_DIR` (folder with `terminal64.exe`), `BATMAN_WINE`, `BATMAN_WINEPREFIX`. On macOS the defaults match the official MetaTrader 5 app.

## Passcode

- Stored only as a salted PBKDF2 hash in `portal/.passcode.json` (git-ignored).
- 5 wrong tries → locked for 60 s, doubling each time.
- Forgot it? Stop the server, delete `portal/.passcode.json`, start again and set a new one.
- The server listens on `127.0.0.1` only, so other devices on the network cannot open it.
