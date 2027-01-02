"""
Tests for the MT5 accounts: signing in, switching, going back after a failure, and where the password may be.

    cd portal && ./.venv/bin/python -m unittest discover tests
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("BATMAN_STORE_DIR", _TMP.name + "/store")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

with mock.patch("threading.Thread.start"):
    import server
from accounts import AccountError, Accounts, set_common

PASSWORD = "S3cret!pass"
COMMON = "[Common]\r\nEnvironment=ABC=\r\nLogin=111\r\nServer=Old-Demo\r\nNewsEnable=1\r\n[Experts]\r\nEnabled=1\r\nLogin=7\r\n".encode("utf-16")


class FakeMt5:
    """MT5 as files: it signs in with the login in its settings and lets the EA report."""

    def __init__(self, home, live):
        self.home, self.live, self.up, self.passwords = home, live, True, {"111": "old"}
        self.type, self.answer, self.ini_seen, self.stuck, self.investor = "demo", "ok", None, False, False
        (home / "Config").mkdir(parents=True)
        (home / "logs").mkdir()
        (home / "MQL5/Profiles/Charts/Default").mkdir(parents=True)
        (home / "MQL5/Profiles/Charts/Default/chart01.chr").write_text("gold")
        (home / "Config/common.ini").write_bytes(COMMON)
        self.report("111", "Old-Demo", "demo")

    def report(self, login, srv, kind, positions=()):
        self.status = dict(positions=list(positions), algo_trading_on=True,
                           account=dict(login=int(login), server=srv, trade_mode=kind, currency="USD", balance=10000.0, equity=10000.0))

    def journal(self, text):
        with open(self.home / "logs/20270102.log", "ab") as f:
            f.write(f"NH\t0\t10:14:07.744\tNetwork\t{text}\r\n".encode("utf-16-le"))

    def running(self): return self.up

    def quit(self, timeout=90):
        if not self.stuck:
            self.up, self.status = False, None
        return not self.stuck

    def force_quit(self): self.stuck = self.up = False

    def config_dir(self): return self.home / "Config"

    def login_file(self): return self.home / "batman_login_x.ini"

    def start(self, ini):
        self.ini_seen = (ini.read_text(), ini.stat().st_mode & 0o777)
        v = dict(x.split("=", 1) for x in self.ini_seen[0].splitlines() if "=" in x)
        if self.answer == "ok":
            self.passwords[v["Login"]] = v["Password"]
        (self.home / "MQL5/Profiles/Charts/Default/chart01.chr").write_text("changed")
        self.sign_in(v["Login"], v["Server"], False)

    def open(self):
        text = (self.home / "Config/common.ini").read_bytes().decode("utf-16").split("[Experts]")[0]
        v = dict(x.split("=", 1) for x in text.splitlines() if "=" in x)
        self.sign_in(v["Login"], v["Server"], True)

    def sign_in(self, login, srv, ea):
        self.up = True
        if login not in self.passwords:
            return self.journal(f"'{login}': authorization on {srv} failed (Invalid account)") if self.answer == "refused" else None
        self.journal(f"'{login}': authorized on {srv} through Access Point IN 2 (ping: 131.90 ms, build 6416)")
        if self.investor:
            self.journal(f"'{login}': trading has been disabled - investor mode")
        if ea:
            self.report(login, srv, self.type if login != "111" else "demo")


class Switch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = self.root / "live"
        self.live.mkdir()
        (self.live / "trades.csv").write_text("old trades")
        self.mt5 = FakeMt5(self.root / "mt5", self.live)
        status = lambda m: dict(online=True, status=self.mt5.status) if m == "gold" and self.mt5.status else dict(online=False)
        self.desk = Accounts(self.root / "store", self.mt5, status, lambda: [self.live])
        self.desk.state()                          # notes the account in use
        clock = [1000.0]                           # waiting costs no real time
        self.enterContext(mock.patch("accounts.time.time", lambda: clock[0]))
        self.enterContext(mock.patch("accounts.time.sleep", lambda s: clock.__setitem__(0, clock[0] + s)))

    def use(self, login="222", password=PASSWORD, server="New-Demo", **kw):
        self.desk.begin(dict(login=login, password=password, server=server, **kw))()
        return self.desk.state()

    def current(self):
        return next(a["login"] for a in self.desk.state()["accounts"] if a["current"])

    def common(self):
        return (self.mt5.home / "Config/common.ini").read_bytes()

    def assertBack(self, state, words):
        """The switch failed with these words and everything is as before."""
        self.assertEqual(state["job"]["status"], "failed")
        self.assertIn(words, state["job"]["error"])
        self.assertEqual((self.common(), self.current(), self.mt5.up), (COMMON, "111", True))
        self.assertEqual((self.live / "trades.csv").read_text(), "old trades")
        self.assertEqual((self.mt5.home / "MQL5/Profiles/Charts/Default/chart01.chr").read_text(), "gold")
        self.assertNoPassword(state)

    def assertNoPassword(self, state):
        self.assertNotIn(PASSWORD, json.dumps(state))
        for f in self.root.rglob("*"):
            if f.is_file():
                self.assertNotIn(PASSWORD.encode(), f.read_bytes().replace(b"\0", b""), f)

    def test_new_account(self):
        s = self.use(name="FTMO trial")
        self.assertEqual((s["job"]["status"], s["job"]["note"]), ("done", ""))
        self.assertEqual(s["accounts"][0], dict(login="222", name="FTMO trial", server="New-Demo", type="demo", currency="USD", balance=10000.0, current=True))
        if os.name == "posix":                     # Windows has no such rights, and no account switch
            self.assertEqual(self.mt5.ini_seen[1], 0o600)
        self.assertIn("KeepPrivate=1", self.mt5.ini_seen[0])
        self.assertNoPassword(s)
        self.assertFalse((self.live / "trades.csv").exists())
        self.assertEqual((self.mt5.home / "MQL5/Profiles/Charts/Default/chart01.chr").read_text(), "gold")

    def test_and_back_without_a_password(self):
        self.use()
        (self.live / "trades.csv").write_text("new trades")
        s = self.use("111", "", "")
        self.assertEqual((s["job"]["status"], self.current()), ("done", "111"))
        self.assertEqual((self.live / "trades.csv").read_text(), "old trades")
        self.assertEqual((self.live / "accounts/222/trades.csv").read_text(), "new trades")
        self.assertEqual(self.common(), set_common(COMMON, "111", "Old-Demo"))

    def test_wrong_password(self):
        self.mt5.answer = "refused"
        self.assertBack(self.use(), "refused the login")

    def test_unknown_server(self):
        self.mt5.answer = "silent"
        self.assertBack(self.use(), "Check the server name")

    def test_real_money(self):
        self.mt5.type = "real"
        self.assertBack(self.use(), "real-money account")

    def test_read_only_password(self):
        self.mt5.investor = True
        self.assertBack(self.use(), "read-only")

    def test_mt5_does_not_close(self):
        self.mt5.stuck = True
        s = self.use()
        self.assertEqual((s["job"]["status"], self.common(), self.mt5.ini_seen), ("failed", COMMON, None))

    def test_open_trade_blocks(self):
        self.mt5.report("111", "Old-Demo", "demo", positions=[{}])
        with self.assertRaisesRegex(AccountError, "trade is open"):
            self.use()
        self.assertFalse(self.desk.busy())

    def test_trade_opened_after_the_check(self):
        work = self.desk.begin(dict(login="222", password=PASSWORD, server="New-Demo"))
        self.mt5.report("111", "Old-Demo", "demo", positions=[{}])
        work()
        self.assertEqual(self.desk.state()["job"]["status"], "failed")
        self.assertIsNone(self.mt5.ini_seen)

    def test_bad_input(self):
        for bad in (dict(login="12x"), dict(password="a b c d"), dict(password=PASSWORD + "\nLogin=5"), dict(server="x\r\n[Experts]"),
                    dict(server=""), dict(password="")):
            with self.subTest(bad), self.assertRaises(AccountError) as e:
                self.use(**bad)
            self.assertNotIn(PASSWORD, str(e.exception))

    def test_one_switch_at_a_time(self):
        work = self.desk.begin(dict(login="222", password=PASSWORD, server="New-Demo"))
        with self.assertRaisesRegex(AccountError, "already running"):
            self.use("333")
        work()

    def test_remove(self):
        self.use()
        with self.assertRaises(AccountError):
            self.desk.remove("222")
        self.desk.remove("111")
        self.assertEqual([a["login"] for a in self.desk.state()["accounts"]], ["222"])

    def test_settings_file(self):
        new = set_common(COMMON, "5", "S").decode("utf-16")
        self.assertEqual(new, "[Common]\r\nLogin=5\r\nServer=S\r\nEnvironment=ABC=\r\nNewsEnable=1\r\n[Experts]\r\nEnabled=1\r\nLogin=7\r\n")


class Routes(unittest.TestCase):
    def setUp(self):
        self.web = server.app.test_client()

    def test_needs_the_passcode(self):
        for r in (self.web.get("/api/accounts"), self.web.post("/api/accounts/use", json={}), self.web.delete("/api/accounts/1")):
            self.assertEqual(r.status_code, 401)

    def test_list(self):
        with mock.patch.object(server, "_authed", lambda: True):
            r = self.web.get("/api/accounts")
        self.assertEqual((r.status_code, r.json["accounts"], r.json["available"]), (200, [], False))

    def test_not_during_a_backtest_and_the_other_way_round(self):
        with mock.patch.object(server, "_authed", lambda: True), mock.patch.object(server, "MT5_ALWAYS_ON", True), \
                mock.patch.object(server, "mt5_installed", lambda: True):
            with mock.patch.object(server, "JOBS", [dict(status="running")]):
                r = self.web.post("/api/accounts/use", json=dict(login="222", password=PASSWORD, server="New-Demo"))
                self.assertEqual((r.status_code, "backtest" in r.json["error"]), (400, True))
            with mock.patch.object(server.ACCOUNTS, "busy", lambda: True):
                self.assertTrue(self.web.get("/healthz").json["busy"])
                r = self.web.post("/api/tester/run", json=dict(symbol="XAUUSD", timeframes=["M5"], model="ohlc_m1", **{"from": "2026-01-01", "to": "2026-02-01"}))
                self.assertIn("changing its account", r.json["error"])


if __name__ == "__main__":
    unittest.main()
