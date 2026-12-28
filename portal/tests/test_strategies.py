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
from strategies import DEFAULT_PARAMS, FIELDS, MT5_TF, PRESETS, RIZZY, SCALP, StrategyError, clean_params, tester_inputs


def strategy(**kw):
    return dict(dict(name="Fast gold", description="", symbol="XAUUSD", timeframes=["H1", "M5"],
                     params=dict(DEFAULT_PARAMS, fast_ema=10)), **kw)


class Params(unittest.TestCase):
    def test_every_field_is_an_ea_input_with_the_same_default(self):
        ea = (PORTAL.parent / "mt5/Experts/BatmanGold.mq5").read_text(encoding="utf-8")
        enum = {name: int(n) for name, n in re.findall(r"^\s+(STRAT_\w+)\s*=\s*(\d+)", ea, re.M)}
        self.assertEqual(sorted(enum.values()), sorted(n for n, _ in FIELDS[0]["options"]))
        for f in FIELDS:
            m = re.search(rf"^input\s+(\w+)\s+{f['input']}\s*=\s*([^;]+);", ea, re.M)
            self.assertIsNotNone(m, f["input"])
            self.assertEqual({"double": "float", "ENUM_STRATEGY": "choice", "ENUM_TIMEFRAMES": "choice"}.get(m[1], m[1]), f["type"])
            default = m[2].strip()
            if default.startswith("PERIOD_"):
                default = str(MT5_TF[default[7:]])
            self.assertEqual(enum[default] if default in enum else json.loads(default), f["default"])

    def test_defaults_are_valid(self):
        self.assertEqual(clean_params({}), DEFAULT_PARAMS)

    def test_bad_values_are_rejected(self):
        for bad in (dict(fast_ema=50), dict(entry=3), dict(entry=True), dict(bias_tf=7), dict(entry=SCALP, basket_stop_pct=3), dict(entry=SCALP, entry_pct=9), dict(entry=RIZZY, early_exit_pct=0), dict(fast_ema=1), dict(fast_ema=10.5), dict(fast_ema="10"), dict(fast_ema=True),
                    dict(rr=float("nan")), dict(rr=float("inf")), dict(use_fixed_lot=1), dict(start_hour=20),
                    dict(daily_stop_pct=5, max_stop_pct=4), dict(fixed_lot=2),
                    dict(use_fixed_lot=False, risk_pct=2), dict(daily_stop_pct=5.5)):
            with self.subTest(bad), self.assertRaises(StrategyError):
                clean_params(bad)

    def test_tester_inputs(self):
        lines = tester_inputs(dict(DEFAULT_PARAMS, use_fixed_lot=False, sl_atr_mult=1.25))
        self.assertEqual(len(lines), len(FIELDS))
        for want in ("InpUseFixedLot=false", "InpSLATRMult=1.25", "InpFixedLot=0.1", "InpSlowEMA=50", "InpStrategy=0"):
            self.assertIn(want, lines)
        self.assertIn("InpStrategy=1", tester_inputs(dict(DEFAULT_PARAMS, entry=RIZZY)))
        scalper = tester_inputs(PRESETS["gold-scalper"]["params"])
        for want in ("InpStrategy=2", "InpScBiasTF=5", "InpSLATRMult=5", "InpScTrendExit=true"):
            self.assertIn(want, scalper)
        self.assertIn("InpScBiasTF=16385", tester_inputs(dict(DEFAULT_PARAMS, bias_tf=MT5_TF["H1"])))


class Api(unittest.TestCase):
    def setUp(self):
        for f in (server.STORE.file, server.STORE.runs_file, server.STORE.presets_file):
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
        with mock.patch.dict(server.REOPEN, state="waiting"):
            self.assertEqual(c.get("/healthz").json, dict(ok=True, busy=True))

    def test_starts_with_the_built_in_strategies(self):
        items = self.c.get("/api/strategies").json["strategies"]
        self.assertEqual([(s["name"], s["params"]) for s in items], [
            ("EMA crossover", DEFAULT_PARAMS), ("Little Rizzy", dict(DEFAULT_PARAMS, entry=RIZZY, use_fixed_lot=False)),
            ("Gold Scalper", PRESETS["gold-scalper"]["params"])])
        for p in PRESETS.values():
            self.assertEqual(clean_params(p["params"]), p["params"])

    def test_a_list_from_before_little_rizzy_gets_it_once(self):
        old = self.create().json["strategy"]
        del old["params"]["entry"], old["params"]["bb_period"]          # saved before these settings existed
        server.STORE.file.write_text(json.dumps([old]))
        server.STORE.presets_file.unlink()
        items = self.c.get("/api/strategies").json["strategies"]
        self.assertEqual([s["name"] for s in items], ["Fast gold", "Little Rizzy", "Gold Scalper"])
        self.assertEqual(self.run_backtest(old["id"]).status_code, 200)
        self.assertIn("InpStrategy=0\r\n", server._ini_text(server.JOBS[0]))
        renamed = self.c.put("/api/strategies/" + old["id"], json=strategy(name="Renamed")).json["strategy"]
        self.assertEqual(renamed["version"], 1)                         # new defaults are not a change of settings
        self.c.delete("/api/strategies/" + items[1]["id"])
        self.assertEqual([s["name"] for s in self.c.get("/api/strategies").json["strategies"]], ["Renamed", "Gold Scalper"])

    def test_scalper_never_runs_above_its_trend_timeframe(self):
        params = PRESETS["gold-scalper"]["params"]
        self.assertEqual(self.create(params=params).status_code, 400)                   # H1 and M5, trend from M5
        s = self.create(params=params, timeframes=["M1", "M5"]).json["strategy"]
        r = self.run_backtest(s["id"])                                                  # asks for M5 and H1
        self.assertEqual((r.status_code, server.JOBS), (400, []))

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

    def test_steps_and_progress_of_a_run(self):
        self.run_backtest("")
        job = server.JOBS[0]
        job.update({"from": "2026-01-01", "to": "2026-01-11"}, close_mt5=True)
        steps = lambda: [s["state"] for s in self.c.get("/api/tester/jobs").json["jobs"][0]["steps"]]
        seen, base = [], Path(os.environ["BATMAN_DATA_DIR"])

        def mt5_exits_on_third_look():                  # stands in for terminal64.exe during the run
            seen.append(steps())
            if len(seen) == 1:
                (base / "progress").mkdir(parents=True, exist_ok=True)
                (base / "progress" / f"{job['id']}.json").write_text('{"time":"2026-01-06T00:00:00","trades":4,"balance":10100.5}')
            return None if len(seen) < 3 else 0

        with mock.patch.object(server, "mt5_installed", return_value=True), \
                mock.patch.object(server, "mt5_running", side_effect=lambda: not seen), \
                mock.patch.object(server, "mt5_quit", return_value=True), \
                mock.patch.object(server, "MT5_DIR", Path(_TMP.name)), \
                mock.patch.object(server, "_win_path", return_value="x.ini"), \
                mock.patch.object(server, "_ini_text", return_value=""), \
                mock.patch.object(server, "_find_result", return_value="run9"), \
                mock.patch.object(server.time, "sleep"), \
                mock.patch.dict(server.REOPEN), \
                mock.patch.object(server.subprocess, "Popen") as popen:
            popen.return_value.poll.side_effect = mt5_exits_on_third_look
            server._run_job(job)
            self.assertEqual(server.REOPEN["state"], "waiting")
        self.assertEqual(seen[0], ["done", "done", "running", "waiting", "waiting"])
        self.assertEqual(seen[1], ["done", "done", "done", "running", "waiting"])
        self.assertEqual(job["progress"], dict(percent=50.0, sim_date="2026-01-06", trades=4, balance=10100.5))
        self.assertEqual((job["status"], job["run_id"]), ("done", "run9"))
        self.assertFalse((base / "progress" / f"{job['id']}.json").exists())

    def test_a_run_on_the_server_always_closes_mt5(self):
        for always_on in (False, True):
            server.JOBS.clear()
            with self.subTest(always_on), mock.patch.object(server, "MT5_ALWAYS_ON", always_on):
                self.run_backtest("")
                self.assertEqual(server.JOBS[0]["close_mt5"], always_on)

    def test_close_removes_a_row_and_stops_a_running_test(self):
        self.run_backtest(""); self.run_backtest("")
        done, running, queued, last = server.JOBS
        done["status"] = "done"; running.update(status="running", step="test")
        for j in (done, running, queued):
            self.assertEqual(self.c.post(f"/api/tester/jobs/{j['id']}/close").status_code, 200)
        self.assertEqual(server.JOBS, [running, last])
        self.assertTrue(running["stop"])
        half = Path(os.environ["BATMAN_DATA_DIR"]) / "results/half"
        other = half.with_name("other")
        for folder, tag in ((half, running["id"]), (other, "x")):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "run.json").write_text(json.dumps(dict(tag=tag)))
        with self.assertRaises(server.Stopped):
            server._wait_while(lambda: True, running, server.time.time() + 5)
        with mock.patch.object(server, "mt5_running", return_value=True), mock.patch.object(server.time, "sleep"), \
                mock.patch.object(server, "mt5_quit", return_value=False), mock.patch.object(server, "mt5_force_quit") as force:
            server._stop_job(running)
        force.assert_called_once()
        self.assertEqual((running["status"], half.exists(), other.exists()), ("cancelled", False, True))

    def test_mt5_that_stays_open_after_the_test_is_closed(self):
        self.run_backtest("")
        job, now, up = server.JOBS[0], [1000.0], [True]
        job.update(status="running", step="test", started_at=1000.0)
        folder = Path(os.environ["BATMAN_DATA_DIR"]) / "results/finished"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "run.json").write_text(json.dumps(dict(tag=job["id"])))
        with mock.patch.object(server.time, "time", side_effect=lambda: now[0]), \
                mock.patch.object(server.time, "sleep", side_effect=lambda s: now.__setitem__(0, now[0] + s)), \
                mock.patch.object(server, "mt5_running", side_effect=lambda: up[0]), \
                mock.patch.object(server, "mt5_quit", return_value=False), \
                mock.patch.object(server, "mt5_force_quit", side_effect=lambda: up.__setitem__(0, False)) as force:
            self.assertTrue(server._wait_while(lambda: up[0], job, now[0] + 3600))
        force.assert_called_once()
        self.assertEqual(job["step"], "save")
        self.assertLess(now[0] - 1000, server.EXIT_GRACE_SEC + 5)

    def test_a_hung_mt5_is_killed_when_wine_does_not_answer(self):
        ran = []

        def run(cmd, **kw):
            ran.append(cmd)
            if "taskkill" in cmd:
                raise server.subprocess.TimeoutExpired(cmd, 1)

        with mock.patch.object(server, "USES_WINE", True), mock.patch.object(server.subprocess, "run", run):
            self.assertFalse(server.mt5_quit())
            server.mt5_force_quit()
        for name in ("terminal64.exe", "metatester64.exe"):
            self.assertIn(["pkill", "-9", "-f", name], ran)

    def test_jobs_are_listed_in_the_order_they_run(self):
        self.run_backtest(""); self.run_backtest("")
        for j, status in zip(server.JOBS, ("done", "running", "queued", "queued")):
            j.update(status=status, finished_at=1 if status == "done" else None)
        ids = [j["id"] for j in server.JOBS]
        self.assertEqual([j["id"] for j in self.c.get("/api/tester/jobs").json["jobs"]], ids[1:] + ids[:1])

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
