# deploy/windows/ - BATMAN on a Windows server

Runs the portal and keeps the BatmanGold EA up to date on a Windows server (for example AWS EC2).
The server fetches new code from GitHub by itself; nothing connects in to the server.

## Set up (once)

1. Install MetaTrader 5 and open it once. **Leave Algo Trading off.**
2. Start menu → right-click **Windows PowerShell** → **Run as administrator** → paste:

   ```powershell
   irm https://raw.githubusercontent.com/Abhishek-kmr525/BATMAN-NEW/claude/adoring-maxwell-j24gn4/deploy/windows/setup.ps1 | iex
   ```

3. Wait for **BATMAN SETUP DONE**, then open **BATMAN Portal** on the desktop and set a passcode.

Git and Python are installed if they are missing. Running the command again is safe.

## Before you turn Algo Trading on

- Run the EA on **one computer per account**. If it already runs on another computer on the same account, both copies can open the same trade. Take it off the chart there first.
- Then attach BatmanGold to the chart as described in `mt5/README.md`. The scripts never do this.

## How updates work

The scheduled task **BATMAN** (`agent.ps1`) starts at logon, keeps the portal running, and runs `update.ps1` every minute:

- New commits on the followed branch are installed. Code that does not start is undone.
- A changed EA is compiled in a separate folder first. MT5 gets it only if it compiles, and an EA that is on a chart then restarts with the new version.
- Nothing is updated during a portal backtest.

So **anything merged into that branch is live on the server within a minute or two**. To follow another branch, change `C:\BATMAN\config.json`.

## Good to know

- Close Remote Desktop with the **X** (disconnect). **Sign out** closes MT5 and the portal.
- After a restart of the server, log in once by Remote Desktop and open MT5.
- The portal can control trading, so it answers only on the server itself. Do not open port 8050 in the AWS security group.

| Path | What |
|---|---|
| `C:\BATMAN\app` | the code (do not edit; updates overwrite it) |
| `C:\BATMAN\store` | saved strategies |
| `C:\BATMAN\logs\deploy.log` | updates and restarts |
| `C:\BATMAN\logs\portal.err.log` | portal errors |
