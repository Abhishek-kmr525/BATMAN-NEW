"""
Tests for the live order flow: reading the candles, bad answers and pacing. No network is used.

    cd portal && ./.venv/bin/python -m unittest discover tests
"""

import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import flow

# a real answer has this shape: start, open, high, low, close, volume, end, volume in USD, trades, bought volume, bought USD, unused
CANDLE = [1797984000000, "3612.52", "3613.04", "3612.00", "3612.40", "683.330", 1797984059999, "2468506.98", 916, "353.455", "1276793.12", "0"]
RAW = json.dumps([CANDLE]).encode()
IN_TIME = 1797984030


class Parsing(unittest.TestCase):
    def test_bought_and_sold(self):
        self.assertEqual(flow.parse(RAW), [dict(at=1797984000, price=3612.4, bought=353.455, sold=329.875)])

    def test_refuses_other_answers(self):
        too_much = CANDLE[:9] + ["700.0"] + CANDLE[10:]
        for bad in ([], {"code": -1121, "msg": "Invalid symbol."}, [too_much], [[1, 2]]):
            with self.assertRaises((ValueError, IndexError)):
                flow.parse(json.dumps(bad))


class Reading(unittest.TestCase):
    def setUp(self):
        self.clock = 1000.0
        self.f = flow.Flow()
        for p in (mock.patch("flow.time.monotonic", lambda: self.clock), mock.patch("flow.time.time", lambda: IN_TIME), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def read(self, result):
        with mock.patch("flow.download", **{"side_effect" if isinstance(result, Exception) else "return_value": result}) as d:
            return self.f.public(), d.call_count

    def test_reads_at_most_every_few_seconds(self):
        out, calls = self.read(RAW)
        self.assertEqual((calls, out["late"], out["problem"], len(out["minutes"])), (1, False, None, 1))
        self.clock += flow.READ_SEC - 1
        self.assertEqual(self.read(RAW)[1], 0)
        self.clock += 1
        self.assertEqual(self.read(RAW)[1], 1)

    def test_a_failure_keeps_the_last_numbers(self):
        self.read(RAW)
        self.clock += flow.READ_SEC
        out, _ = self.read(OSError("no network"))
        self.assertEqual((out["problem"], len(out["minutes"])), ("no_answer", 1))
        self.clock += flow.RETRY_SEC - 1
        self.assertEqual(self.read(RAW)[1], 0)

    def test_waits_long_when_refused(self):
        def refused(code, headers=None):
            return urllib.error.HTTPError(flow.URL, code, "x", headers or {}, None)
        out, _ = self.read(refused(451))
        self.assertEqual((out["problem"], out["late"], out["minutes"]), ("refused", True, []))
        self.clock += flow.BLOCKED_SEC - 1
        self.assertEqual(self.read(RAW)[1], 0)
        self.clock += 1
        self.read(refused(429, {"Retry-After": "5000"}))
        self.clock += 4999
        self.assertEqual(self.read(RAW)[1], 0)

    def test_old_numbers_are_late(self):
        with mock.patch("flow.time.time", lambda: IN_TIME + 600):
            self.assertTrue(self.read(RAW)[0]["late"])

    def test_a_second_request_does_not_wait_for_a_running_read(self):
        with self.f.reading:
            self.assertEqual(self.read(RAW)[1], 0)


if __name__ == "__main__":
    unittest.main()
