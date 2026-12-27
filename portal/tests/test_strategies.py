"""
Tests for saved strategies: validation, storage, the API and the tester .ini.

    cd portal && ./.venv/bin/python -m unittest discover tests

MT5 is never started: jobs stay in the queue because the worker is replaced.
"""

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_TMP = tempfile.TemporaryDirectory()
os.environ["BATMAN_STORE_DIR"] = _TMP.name + "/store"
os.environ["BATMAN_DATA_DIR"] = _TMP.name + "/batman"
PORTAL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PORTAL))

with mock.patch("threading.Thread.start"):          # no tester worker during tests
    import server
from strategies import DEFAULT_PARAMS, FIELDS, StrategyError, clean_params, tester_inputs


def strategy(**kw):
    return dict(dict(name="Fast gold", description="", symbol="XAUUSD", timeframes=["H1", "M5"],
                     params=dict(DEFAULT_PARAMS, fast_ema=10)), **kw)


class Params(unittest.TestCase):
    def test_every_field_is_an_ea_input_with_the_same_default(self):
        ea = (PORTAL.parent / "mt5/Experts/BatmanGold.mq5").read_text(encoding="utf-8")
        for f in FIELDS:
            m = re.search(rf"^input\s+(\w+)\s+{f['input']}\s*=\s*([^;]+);", ea, re.M)
            self.assertIsNotNone(m, f["input"])
            self.assertEqual({"double": "float"}.get(m[1], m[1]), f["type"])
            self.assertEqual(json.loads(m[2].strip()), f["default"])

    def test_defaults_are_valid(self):
        self.assertEqual(clean_params({}), DEFAULT_PARAMS)

    def test_bad_values_are_rejected(self):
        for bad in (dict(fast_ema=50), dict(fast_ema=1), dict(fast_ema=10.5), dict(fast_ema="10"), dict(fast_ema=True),
                    dict(rr=float("nan")), dict(rr=float("inf")), dict(use_fixed_lot=1), dict(start_hour=20),
                    dict(daily_stop_pct=5, max_stop_pct=4), dict(fixed_lot=2),
                    dict(use_fixed_lot=False, risk_pct=2), dict(daily_stop_pct=5.5)):
            with self.subTest(bad), self.assertRaises(StrategyError):
                clean_params(bad)

    def test_tester_inputs(self):
        lines = tester_inputs(dict(DEFAULT_PARAMS, use_fixed_lot=False, sl_atr_mult=1.25))
        self.assertEqual(len(lines), len(FIELDS))
        for want in ("InpUseFixedLot=false", "InpSLATRMult=1.25", "InpFixedLot=0.1", "InpSlowEMA=50"):
            self.assertIn(want, lines)


class Api(unittest.TestCase):
    def setUp(self):
        for f in (server.STORE.file, server.STORE.runs_file):
            f.unlink(missing_ok=True)
        server.JOBS.clear()
        self.c = server.app.test_client()
        with self.c.session_transaction() as s:
            s.update(ok=True, v=server.SECRET.get("salt"))

    def create(self, **kw):
        return self.c.post("/api/strategies", json=strategy(**kw))

    def run_backtest(self, sid):
        cfg = self.c.get("/api/tester/config").json["defaults"]
        return self.c.post("/api/tester/run", json=dict(cfg, timeframes=["M5", "H1"], strategy_id=sid))

    def test_needs_login(self):
        c = server.app.test_client()
        self.assertEqual(c.get("/api/strategies").status_code, 401)
        self.assertEqual(c.post("/api/strategies", json=strategy()).status_code, 401)

    def test_healthz_reports_a_waiting_backtest(self):
        c = server.app.test_client()                    # no login
        self.assertEqual(c.get("/healthz").json, dict(ok=True, busy=False))
        self.run_backtest("")
        self.assertEqual(c.get("/healthz").json, dict(ok=True, busy=True))
        for job in server.JOBS:
            job["status"] = "done"
        self.assertEqual(c.get("/healthz").json, dict(ok=True, busy=False))
        server.JOBS[0]["reopen_mt5"] = True
        self.assertEqual(c.get("/healthz").json, dict(ok=True, busy=True))

    def test_starts_with_the_ea_defaults(self):
        items = self.c.get("/api/strategies").json["strategies"]
        self.assertEqual([(s["name"], s["params"]) for s in items], [("EMA crossover", DEFAULT_PARAMS)])

    def test_create_edit_delete(self):
        s = self.create().json["strategy"]
        self.assertEqual((s["version"], s["timeframes"]), (1, ["M5", "H1"]))
        url = "/api/strategies/" + s["id"]
        self.assertEqual(self.c.put(url, json=strategy(name="Renamed")).json["strategy"]["version"], 1)
        r = self.c.put(url, json=strategy(params=dict(DEFAULT_PARAMS, fast_ema=12)))
        self.assertEqual(r.json["strategy"]["version"], 2)
        self.assertEqual(self.c.delete(url).status_code, 200)
        self.assertEqual(self.c.delete(url).status_code, 404)
        self.assertEqual(self.c.put(url, json=strategy()).status_code, 404)

    def test_deleting_all_does_not_bring_the_default_back(self):
        for s in self.c.get("/api/strategies").json["strategies"]:
            self.c.delete("/api/strategies/" + s["id"])
        self.assertEqual(self.c.get("/api/strategies").json["strategies"], [])

    def test_invalid_strategies(self):
        self.create()
        for bad in (dict(name=" "), dict(name="fast GOLD"), dict(symbol="X\r\nInpMagic=1"),
                    dict(timeframes=[]), dict(timeframes=["M7"]), dict(params=None)):
            with self.subTest(bad):
                self.assertEqual(self.create(**dict(dict(name="Other"), **bad)).status_code, 400)
        self.assertEqual(self.c.post("/api/strategies", data="x").status_code, 400)

    def test_damaged_file_is_not_overwritten(self):
        self.create()
        server.STORE.file.write_text("{oops")
        self.assertEqual(self.create(name="B").status_code, 500)
        self.assertEqual(server.STORE.file.read_text(), "{oops")

    def test_run_uses_the_version_at_the_time_of_queueing(self):
        s = self.create().json["strategy"]
        self.assertEqual(self.run_backtest(s["id"]).status_code, 200)
        self.c.put("/api/strategies/" + s["id"], json=strategy(params=dict(DEFAULT_PARAMS, fast_ema=30)))
        self.assertEqual([j["timeframe"] for j in server.JOBS], ["M5", "H1"])
        for job in server.JOBS:
            self.assertIn("InpFastEMA=10\r\n", server._ini_text(job))
            self.assertEqual(server.STORE.runs()[job["id"]]["version"], 1)

    def test_run_without_strategy_writes_the_defaults(self):
        self.assertEqual(self.run_backtest("").status_code, 200)
        self.assertIn("InpFastEMA=20\r\n", server._ini_text(server.JOBS[0]))
        self.assertEqual(self.run_backtest("gone").status_code, 400)

    def test_result_is_linked_even_after_delete(self):
        s = self.create().json["strategy"]
        self.run_backtest(s["id"])
        folder = Path(os.environ["BATMAN_DATA_DIR"]) / "results/run1"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "run.json").write_text(json.dumps(dict(tag=server.JOBS[0]["id"], metrics={})))
        mine = [x for x in self.c.get("/api/strategies").json["strategies"] if x["id"] == s["id"]][0]
        self.assertEqual((mine["run_count"], mine["last_run"]["_id"]), (1, "run1"))
        self.c.delete("/api/strategies/" + s["id"])
        self.assertEqual(self.c.get("/api/backtests/run1").json["run"]["saved_strategy"]["name"], "Fast gold")


if __name__ == "__main__":
    unittest.main()
