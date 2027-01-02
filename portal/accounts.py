"""
MT5 accounts for the BATMAN portal: a list of accounts, signing in to a new one, and switching.

MT5 uses one account at a time. A switch closes MT5, and only while the EA has no open trade:
  1. New account or new password: MT5 is started once with a temporary /config file that holds the
     login. MT5 signs in and keeps the password in its own encrypted account database.
  2. Login and Server are set in MT5's common.ini and MT5 is started the normal way, so it also
     comes back on this account after a backtest, an update or a reboot.
If a step fails, or the account turns out to hold real money, MT5 goes back to the account before.

The password is never saved by the portal, returned to a page, logged, or put in an error. The
temporary file is readable by this user only and is deleted as soon as MT5 has answered.

In:  what the user typed, MT5's journal (logs/*.log), the status file of the EA on the chart.
Out: accounts.json in the store folder (login, server, name, type, last balance: no password).
"""

import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

LOGIN_RE = re.compile(r"[1-9]\d{2,17}")
SERVER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._:&()\-]{1,62}[A-Za-z0-9)]")
PASSWORD_RE = re.compile(r"[\x21-\x7e]{4,64}")
MAX_ACCOUNTS = 20
SIGN_IN_SEC = 90                  # MT5 answers in a few seconds once it has found the server
EA_SEC = 60                       # the EA reports every 2 seconds once its chart is open
HISTORY = ("trades.csv", "equity.csv")       # what the EA appends to: each account gets its own
STEPS = {"close": "Close MT5", "signin": "Sign in with the password", "start": "Open MT5 with this account", "check": "Check the account"}


class AccountError(ValueError):
    """Something the user should read. The text never holds a password."""


def write_private(path, text, encoding="utf-8"):
    """Whole file or nothing, readable by this user only from the first byte."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding=encoding, newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def set_common(raw, login, server):
    """common.ini with another Login and Server. Every other line and the encoding stay as they are."""
    enc = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "latin-1"
    lines, out, inside, done = raw.decode(enc).splitlines(), [], False, False
    new = [f"Login={login}", f"Server={server}"]
    for line in lines:
        if line.strip().startswith("["):
            inside = line.strip().lower() == "[common]"
            out.append(line)
            if inside and not done:
                out += new
                done = True
        elif not (inside and line.split("=")[0].strip().lower() in ("login", "server", "password")):
            out.append(line)
    if not done:
        out = ["[Common]", *new, *out]
    return ("\r\n".join(out) + "\r\n").encode(enc)


class Journal:
    """The lines MT5 writes to its journal from now on. `home` is MT5's data folder."""

    def __init__(self, home):
        self.folder = next(Path(home).glob("[Ll]ogs"), Path(home) / "logs")
        self.start = {f.name: f.stat().st_size for f in self.folder.glob("*.log")}

    def about(self, login):
        """What MT5 said about this login, oldest first."""
        out = []
        for f in sorted(self.folder.glob("*.log")):
            try:
                data = f.read_bytes()[self.start.get(f.name, 0):]
            except OSError:
                continue
            text = data[:len(data) // 2 * 2].decode("utf-16-le", errors="ignore")
            out += re.findall(rf"'{login}'\s*:\s*([^\r\n]+)", text)
        return out


class Accounts:
    """`mt5` has the functions that touch the program: running, quit, force_quit, open, start(ini), config_dir.
    `live_status(market)` and `live_dirs()` come from the portal."""

    def __init__(self, store_dir, mt5, live_status, live_dirs):
        self.file, self.mt5 = Path(store_dir) / "accounts.json", mt5
        self.live_status, self.live_dirs = live_status, live_dirs
        self.lock = threading.Lock()
        self.job = None                            # the running or last switch, as the page shows it

    # ---- saved list

    def _load(self):
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"current": None, "accounts": []}

    def _save(self, data):
        write_private(self.file, json.dumps(data, indent=2, ensure_ascii=False))

    def _reports(self):
        """Status of the EA on each chart that is running now."""
        return [s["status"] for s in map(self.live_status, ("gold", "btc")) if s.get("online")]

    def _remember(self, data, acc, name=None):
        """Put what the EA says about its account into the list. True if something changed."""
        row = next((a for a in data["accounts"] if a["login"] == str(acc["login"])), None)
        before = json.dumps(data)
        if not row:
            row = dict(login=str(acc["login"]), name="")
            data["accounts"].append(row)
        row.update({k: v for k, v in dict(server=acc.get("server"), type=acc.get("trade_mode"),
                                          currency=acc.get("currency"), balance=acc.get("balance")).items() if v is not None})
        if name:
            row["name"] = name
        data["current"] = row["login"]
        return json.dumps(data) != before

    def busy(self):
        return bool(self.job and self.job["status"] == "running")

    def state(self):
        """Everything the page shows."""
        with self.lock:
            data, reports = self._load(), self._reports()
            acc = reports[0].get("account") if reports else None
            if acc and acc.get("login") and not self.busy() and self._remember(data, acc):
                self._save(data)
            rows = sorted(data["accounts"], key=lambda a: a["login"] != data["current"])
            job = self.job and {k: v for k, v in self.job.items() if k != "at"}
        return dict(accounts=[dict(a, current=a["login"] == data["current"]) for a in rows], connected=bool(acc),
                    equity=acc.get("equity") if acc else None, algo_on=reports[0].get("algo_trading_on") if acc else None,
                    blocked=self.blocked(reports), job=job)

    def blocked(self, reports=None):
        """Why MT5 may not change its account now, or None."""
        if self.busy():
            return "A change of account is already running."
        for s in self._reports() if reports is None else reports:
            if s.get("positions"):
                return "A trade is open. Wait until it is closed, or close it on the Live page."
            if (s.get("ai") or {}).get("state") == "waiting":
                return "MT5 is waiting to trade an AI idea. Try again when that is over."
        return None

    def remove(self, login):
        """Take an account off the list. MT5's own database is not touched."""
        with self.lock:
            data = self._load()
            if login == data["current"]:
                raise AccountError("This account is in use. Switch to another one first.")
            data["accounts"] = [a for a in data["accounts"] if a["login"] != login]
            self._save(data)

    # ---- switching

    def begin(self, raw):
        """Check what the page sent and mark the switch as running. Returns the work for a thread."""
        raw = raw if isinstance(raw, dict) else {}
        login, password = str(raw.get("login") or "").strip(), str(raw.get("password") or "")
        name, server = " ".join(str(raw.get("name") or "").split())[:40], str(raw.get("server") or "").strip()
        if not LOGIN_RE.fullmatch(login):
            raise AccountError("The login is a number, for example 1234567.")
        with self.lock:
            data = self._load()
            known = next((a for a in data["accounts"] if a["login"] == login), None)
            if not password:
                if not known:
                    raise AccountError("Type the password of this account.")
                if login == data["current"] and self._reports():
                    raise AccountError("MT5 already uses this account.")
                server = known["server"]
            elif not PASSWORD_RE.fullmatch(password):
                raise AccountError("The password must have 4 to 64 characters, without spaces.")
            if not SERVER_RE.fullmatch(server):
                raise AccountError("Type the server name exactly as the broker wrote it, for example FTMO-Demo.")
            if not known and len(data["accounts"]) >= MAX_ACCOUNTS:
                raise AccountError("The list is full. Remove an account first.")
            why = self.blocked()
            if why:
                raise AccountError(why)
            if not self.mt5.config_dir():
                raise AccountError("The settings of MT5 were not found on this computer.")
            keys = [k for k in STEPS if k != "signin" or password]
            self.job = dict(login=login, server=server, status="running", error=None, note="", at=0,
                            steps=[dict(label=STEPS[k], state="waiting") for k in keys])
            before = data["current"]
        return lambda: self._run(login, password, server, name, before)

    def _step(self, at):
        with self.lock:
            for i, s in enumerate(self.job["steps"]):
                s["state"] = "done" if i < at else "running" if i == at else "waiting"
            self.job["at"] = at

    def _run(self, login, password, server, name, before):
        try:
            note = self._switch(login, password, server, name, before)
            with self.lock:
                for s in self.job["steps"]:
                    s["state"] = "done"
                self.job.update(status="done", note=note)
        except Exception as e:                     # only our own words reach the page
            text = str(e) if isinstance(e, AccountError) else f"Something went wrong ({type(e).__name__})."
            with self.lock:
                self.job["steps"][self.job["at"]]["state"] = "failed"
                self.job.update(status="failed", error=text)

    def _close(self):
        """Close an MT5 that holds nothing worth saving. A sign-in window can keep it from closing when asked."""
        if self.mt5.running() and not self.mt5.quit(timeout=20):
            self.mt5.force_quit()

    def _switch(self, login, password, server, name, before):
        self._step(0)
        why = self._open_trade()                   # the page may be older than the newest trade
        if why:
            raise AccountError(why)
        if self.mt5.running() and not self.mt5.quit():
            raise AccountError("MT5 did not close. Nothing was changed.")
        ini, charts = self.mt5.config_dir() / "common.ini", self.mt5.config_dir().parent / "MQL5/Profiles/Charts"
        old, saved = ini.read_bytes(), self.file.parent / "charts-before-switch"
        shutil.rmtree(saved, ignore_errors=True)
        if charts.is_dir():
            shutil.copytree(charts, saved)

        def put_charts_back():
            if saved.is_dir():
                shutil.rmtree(charts, ignore_errors=True)
                shutil.copytree(saved, charts)

        self._move_history(before, login)
        try:
            at = 1
            if password:
                self._step(at)
                self._sign_in(login, password, server)
                put_charts_back()                  # this start was only for the password
                at += 1
            self._step(at)
            ini.write_bytes(set_common(old, login, server))
            journal, started = Journal(ini.parent.parent), time.time()
            self.mt5.open()
            self._wait_signed_in(journal, login, server, password)
            self._step(at + 1)
            note = self._check(journal, login, server, name, started)
        except Exception as e:
            self._close()
            ini.write_bytes(old)
            put_charts_back()
            self._move_history(login, before)
            self.mt5.open()
            text = str(e) if isinstance(e, AccountError) else f"Something went wrong ({type(e).__name__})."
            raise AccountError(text + " MT5 was opened again with the account it had before.") from None
        finally:
            shutil.rmtree(saved, ignore_errors=True)
        return note

    def _open_trade(self):
        return next(("A trade was opened a moment ago. Nothing was changed." for s in self._reports() if s.get("positions")), None)

    def _sign_in(self, login, password, server):
        """Start MT5 once with the password, so that it checks it and keeps it. Algo trading is off in this start."""
        path = self.mt5.login_file()
        journal = Journal(self.mt5.config_dir().parent)
        write_private(path, "\r\n".join(["[Common]", f"Login={login}", f"Password={password}", f"Server={server}", "KeepPrivate=1",
                                         "[Experts]", "AllowLiveTrading=0", "Enabled=0", ""]), encoding="ascii")
        try:
            self.mt5.start(path)
            self._wait_signed_in(journal, login, server, password)
            time.sleep(3)                          # the account is written down after the sign-in
        finally:
            path.unlink(missing_ok=True)
            self._close()

    def _wait_signed_in(self, journal, login, server, password):
        end = time.time() + SIGN_IN_SEC
        while time.time() < end:
            for line in journal.about(login):
                low = line.lower()
                if "authorized on" in low:
                    return
                if "authorization" in low and "failed" in low:
                    raise AccountError("The broker refused the login. Check the login, the password and the server name." if password
                                       else "The broker refused the login. Add the account again with its password.")
            time.sleep(1)
        raise AccountError(f"MT5 could not sign in on the server \"{server}\". Check the server name. MT5 may also not know this broker yet."
                           if password else f"MT5 could not sign in on \"{server}\". Add the account again with its password.")

    def _check(self, journal, login, server, name, started):
        """Wait for the EA on the new account. Real money is not accepted, because the EA is for demo accounts."""
        end, acc, report = time.time() + EA_SEC, None, None
        while time.time() < end and not acc:
            if any("investor" in line.lower() for line in journal.about(login)):
                raise AccountError("This is the read-only (investor) password. The EA needs the main password.")
            for s in self._reports():
                if str(s["account"].get("login")) == login and s["account"].get("server"):
                    acc, report = s["account"], s
            time.sleep(1)
        if acc and acc.get("trade_mode") == "real":
            raise AccountError("This is a real-money account. The portal accepts demo accounts only for now.")
        with self.lock:
            data = self._load()
            self._remember(data, acc or dict(login=login, server=server), name)
            self._save(data)
        if not acc:
            return "MT5 is signed in, but the EA did not report. Its chart may have another gold symbol name at this broker."
        return "" if report.get("algo_trading_on") else "Algo Trading is off in MT5, so the EA does not trade yet."

    def _move_history(self, old, new):
        """Live trades and equity belong to one account: put those of `old` away and bring back those of `new`."""
        if old == new:
            return
        for d in self.live_dirs():
            (d / "command.txt").unlink(missing_ok=True)          # a button pressed for the old account
            for name in HISTORY:
                away, back = d / "accounts" / (old or "unknown") / name, d / "accounts" / (new or "unknown") / name
                if (d / name).exists():
                    away.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(d / name, away)
                if back.exists():
                    os.replace(back, d / name)
