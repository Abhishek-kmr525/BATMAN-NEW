"""
Tests for the live data of the two charts: gold (live/) and BTC (live-btc/).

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


class Markets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        env = mock.patch.dict(os.environ, BATMAN_DATA_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        authed = mock.patch.object(server, "_authed", lambda: True)
        authed.start()
        self.addCleanup(authed.stop)
        self.web = server.app.test_client()

    def chart(self, folder, symbol, pnl):
        d = self.data / folder
        d.mkdir()
        (d / "status.json").write_text(json.dumps(dict(state="running", symbol=symbol, positions=[])))
        (d / "trades.csv").write_text(f"trade_id,symbol,pnl,r_multiple\n1,{symbol},{pnl},1\n")

    def test_each_market_has_its_own_data(self):
        self.chart("live", "XAUUSD", 10)
        self.chart("live-btc", "BTCUSD", -5)
        for query, symbol, net in (("", "XAUUSD", 10), ("?market=gold", "XAUUSD", 10), ("?market=btc", "BTCUSD", -5)):
            with self.subTest(query):
                self.assertEqual(self.web.get("/api/live" + query).json["status"]["symbol"], symbol)
                self.assertEqual(self.web.get("/api/live/trades" + query).json["stats"]["net_profit"], net)

    def test_a_command_reaches_only_its_market(self):
        self.chart("live", "XAUUSD", 10)
        self.chart("live-btc", "BTCUSD", -5)
        self.assertEqual(self.web.post("/api/live/command?market=btc", json=dict(cmd="PAUSE")).status_code, 200)
        self.assertEqual((self.data / "live-btc/command.txt").read_text(), "PAUSE")
        self.assertFalse((self.data / "live/command.txt").exists())

    def test_btc_without_a_chart(self):
        self.chart("live", "XAUUSD", 10)
        self.assertFalse(self.web.get("/api/live?market=btc").json["found"])
        r = self.web.post("/api/live/command?market=btc", json=dict(cmd="PAUSE"))
        self.assertEqual((r.status_code, "BTC" in r.json["error"]), (404, True))

    def test_unknown_market(self):
        for path in ("/api/live", "/api/live/trades", "/api/live/equity"):
            self.assertEqual(self.web.get(path + "?market=../results").status_code, 400)


if __name__ == "__main__":
    unittest.main()
