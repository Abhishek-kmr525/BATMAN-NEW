# deploy/linux/ - BATMAN on an Ubuntu server

Runs MetaTrader 5 (under Wine), the portal and the BatmanGold EA on Ubuntu 24.04 (64-bit x86, 4 GB RAM or more, 30 GB disk). The server fetches new code from GitHub by itself. Only SSH has to be open.

## Set up (once)

On the server, as the normal user:

```bash
curl -fsSL https://raw.githubusercontent.com/Abhishek-kmr525/BATMAN-NEW/claude/adoring-maxwell-j24gn4/deploy/linux/setup.sh | bash
```

It ends with **BATMAN SETUP DONE**. Running it again is safe.

## See MT5 and the portal

Both answer only on the server itself, so open an SSH tunnel first. On a Mac:

```bash
ssh -i KEY.pem -N -L 5901:127.0.0.1:5901 -L 8060:127.0.0.1:8050 ubuntu@SERVER_IP
```

While it runs, open `vnc://127.0.0.1:5901` (Finder → Go → Connect to Server) for the desktop with MT5, and <http://127.0.0.1:8060> for the portal. The desktop password is in `~/batman/vnc-password.txt` on the server.

## Before you turn Algo Trading on

Run the EA on **one computer per account**. If it already runs on another computer on the same account, both copies can open the same trade. Take it off the chart there first, then follow `mt5/README.md`. The scripts never attach the EA or turn Algo Trading on.

## How updates work

`batman-update.timer` runs `update.sh` every minute. New commits on the followed branch are installed, and code that does not start is undone. A changed EA reaches MT5 only if it compiles, and an EA that is on a chart then restarts with the new version. Nothing is updated during a portal backtest.

So **anything merged into that branch is live on the server within a minute or two**. The branch is named in `~/batman/branch`.

## Services

| Service | What |
|---|---|
| `batman-desktop`, `batman-wm` | the private desktop |
| `batman-mt5` | MetaTrader 5, also opened after a reboot |
| `batman-portal` | the portal |
| `batman-update.timer` | updates from GitHub |

Logs: `journalctl -u batman-portal` (or another name). Everything is in `~/batman`: the code in `app`, MetaTrader 5 in `mt5`, saved strategies in `store`.
