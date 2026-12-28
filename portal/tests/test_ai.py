"""
Tests for the AI research: keys stay secret, bad ideas are refused, ideas are followed on real
prices, and only a demo account that the user switched on gets a trade.

    cd portal && ./.venv/bin/python -m unittest discover tests

No AI service and no MT5 is needed: the HTTP call and the EA's files are replaced.
"""

import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ai

KEY = "sk-test-" + "x" * 40
KEYS = {"openai": KEY, "gemini": "AIza" + "x" * 35}
OFFSET = 7200
NOW = time.time()


def candles(step, n, base=2600.0, size=4.0):
    end = int(time.time() + OFFSET) // step * step
    return [[end - step * (n - 1 - k), base, base + size / 2, base - size / 2, base] for k in range(n)]


def market(**kw):
    now = int(time.time()) + OFFSET
    return dict(dict(symbol="XAUUSD", digits=2, time=now, tick_time=now, gmt_offset=OFFSET, bid=2600.0, ask=2600.2,
                     candles=dict(M5=candles(300, 288, size=1), M15=candles(900, 64), H1=candles(3600, 48, size=6),
                                  H4=candles(14400, 42, size=12), D1=candles(86400, 30, size=30))), **kw)


def answer(**kw):
    return dict(dict(decision="buy", entry=2598, stop_loss=2590, take_profit=2614, confidence=60, valid_hours=4,
                     summary="Up trend.", reasons=["a", "b"], risks=["c"]), **kw)


def service(reply=None, status=200):
    """Stands in for both AI services: a model list, or `reply` as the answer."""
    def http(url, headers, body=None, timeout=30):
        http.calls.append((url, headers, body))
        if status != 200:
            return status, {"error": {"code": "insufficient_quota", "message": f"Incorrect API key provided: {KEY}"}}
        text = json.dumps(reply)
        if "openai" in url:
            return 200, ({"data": [{"id": "gpt-6-luna"}, {"id": "gpt-6-luna-audio"}, {"id": "gpt-6.2-sol"}, {"id": "whisper-1"}]} if body is None else
                         {"status": "completed", "output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": text}]}]})
        return 200, ({"models": [{"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]}]} if body is None else
                     {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "hm", "thought": True}, {"text": text}]}}]})
    http.calls = []
    return http


class Desk(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store, self.dir = Path(tmp.name) / "store", Path(tmp.name) / "live"
        self.dir.mkdir()
        self.status = dict(account=dict(login=5, server="Demo", trade_mode="demo"), ai=dict(id="", state="", note=""),
                           limits=dict(session="0:00-24:00"))
        self.online = True
        self.feed = dict(items=[dict(title="Gold up")], events=[], late=[])
        self.desk = ai.AiDesk(self.store, lambda: dict(online=self.online, status=self.status), lambda: self.dir, lambda: self.feed)
        self.write(market())

    def write(self, m):
        (self.dir / "market.json").write_text(json.dumps(m))

    def http(self, *a, **kw):
        s = service(*a, **kw)
        p = mock.patch.object(ai, "_http", s)
        p.start()
        self.addCleanup(p.stop)
        return s

    def key(self, job="research", provider="openai"):
        self.desk.set_job(job, dict(provider=provider, key=KEYS[provider]))

    def run_once(self):
        self.desk.ask_research()
        self.desk.step()
        return self.desk.state()

    # ---- keys

    def test_key_is_saved_privately_and_never_returned(self):
        self.http()
        self.key()
        if os.name == "posix":                             # Windows has no such mode: the folder's own rights count there
            self.assertEqual(stat.S_IMODE(os.stat(self.desk.file).st_mode), 0o600)
        self.assertNotIn(KEY, json.dumps(self.desk.state()))
        job = self.desk.state()["jobs"]["research"]
        self.assertEqual((job["has_key"], job["model"], job["models"]), (True, "gpt-6-luna", ["gpt-6.2-sol", "gpt-6-luna"]))
        self.desk.set_job("research", dict(provider="openai", model="gpt-6.2-sol"))       # keeps the key
        self.assertEqual(self.desk._settings()["jobs"]["research"]["key"], KEY)
        with self.assertRaises(ai.AiError):                                               # another service needs its own
            self.desk.set_job("research", dict(provider="gemini"))
        self.desk.delete_job("research")
        self.assertNotIn(KEY, self.desk.file.read_text())

    def test_errors_never_repeat_the_key(self):
        for status in (0, 400, 401, 403, 404, 429, 500):
            self.http(status=status)
            with self.subTest(status), self.assertRaises(ai.AiError) as e:
                self.key()
            self.assertNotIn(KEY, str(e.exception))
        self.assertFalse(self.desk.file.exists())

    def test_a_key_with_a_line_break_is_refused(self):
        with self.assertRaises(ai.AiError):
            self.desk.set_job("research", dict(provider="openai", key="sk-aaaaaaaaaaaaaaaa\r\nHost: evil"))

    def test_the_key_picks_the_service(self):
        self.http()
        for key, want in ((KEYS["gemini"], "gemini"), ("AQ." + "x" * 40, "gemini"), (KEY, "openai")):
            self.desk.set_job("research", dict(provider="openai" if want == "gemini" else "gemini", key=key))
            self.assertEqual(self.desk.state()["jobs"]["research"]["provider"], want)

    def test_a_key_for_news_only_also_serves_the_research(self):
        self.http(answer())
        self.key("news", "gemini")
        s = self.desk._settings()
        self.assertEqual(s["jobs"]["research"]["key"], KEYS["gemini"])
        self.desk.ask_research()
        del s["jobs"]["research"], s["uses"]                                              # as the first version saved it
        self.desk._save(s)
        with mock.patch("threading.Thread.start"):
            self.desk.start()
        self.assertTrue(self.desk.state()["jobs"]["research"]["has_key"])
        self.desk.delete_job("research")                                                  # removed on purpose: stays away
        with mock.patch("threading.Thread.start"):
            self.desk.start()
        self.assertFalse(self.desk.state()["jobs"]["research"]["has_key"])

    # ---- how much of a key is used

    def usage(self, job="research"):
        return self.desk.state()["jobs"][job].get("usage")

    def test_gemini_requests_are_counted_per_day(self):
        self.http(answer())
        self.assertIsNone(self.usage())
        self.key(provider="gemini")
        self.assertEqual((self.usage()["used"], self.usage()["limit"], self.usage()["estimate"]), (0, 20, True))
        self.run_once()
        self.run_once()
        self.assertEqual(self.usage()["used"], 2)
        self.key("news", "gemini")                                                         # the same key and model
        self.assertEqual((self.usage("news")["used"], self.desk.state()["jobs"]["research"]["shares"]), (2, "news"))
        with mock.patch.object(ai, "google_day", lambda now: ("2099-01-01", 0)):
            self.assertEqual(self.usage()["used"], 0)

    def test_the_limit_google_names_replaces_the_estimate(self):
        self.http(answer())
        self.key(provider="gemini")
        for quota, value, want in (("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "5", (1, 20, True)),
                                   ("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "50", (50, 50, False))):
            error = {"error": {"code": 429, "details": [{"violations": [{"quotaId": quota, "quotaValue": value}]}]}}
            with mock.patch.object(ai, "_http", lambda *a: (429, error)):
                self.assertTrue(self.run_once()["error"])
            u = self.usage()
            self.assertEqual((u["used"], u["limit"], u["estimate"]), want)

    def test_openai_credit(self):
        http = self.http(answer())
        self.key()
        def billed(*a):
            status, data = http(*a)
            return status, dict(data, usage=dict(input_tokens=1_000_000, output_tokens=200_000))
        with mock.patch.object(ai, "_http", billed):
            self.run_once()
        self.assertEqual((self.usage()["used"], self.usage()["limit"]), (0.2, 5.0))
        self.desk.set_job("research", dict(provider="openai", credit=12))
        self.assertEqual((self.usage()["used"], self.usage()["limit"]), (0.2, 12.0))
        with mock.patch.object(ai, "_http", service(status=429)):
            self.run_once()
        self.assertEqual((self.usage()["used"], self.usage()["empty"]), (12.0, True))
        self.desk.set_job("research", dict(provider="openai", credit=20))                  # topped up
        self.assertEqual((self.usage()["used"], self.usage()["empty"]), (0.2, False))
        for bad in (0, -1, True, "5", float("nan")):
            with self.subTest(bad), self.assertRaises(ai.AiError):
                self.desk.set_job("research", dict(provider="openai", credit=bad))

    def test_google_day_starts_at_midnight_in_california(self):
        self.assertEqual(ai.google_day(1798444800 - 1), ("2026-12-27", 1798444800))         # 28 December 08:00 UTC
        self.assertEqual(ai.google_day(1798444800)[0], "2026-12-28")

    # ---- research

    def test_both_services_give_an_idea(self):
        for provider in ai.PROVIDERS:
            calls = self.http(answer()).calls
            self.key(provider=provider)
            s = self.run_once()
            self.assertIsNone(s["error"])
            i = s["ideas"][0]
            self.assertEqual((i["decision"], i["entry"], i["sl"], i["tp"], i["rr"], i["problem"], i["result"], i["ea"]),
                             ("buy", 2598, 2590, 2614, 2.0, None, "waiting", None))
            self.assertIn("Gold up", json.dumps(calls[-1][2]))
            self.assertNotIn(KEYS[provider], calls[-1][0])
        self.assertFalse((self.dir / "ai_idea.txt").exists())                              # switched off by default

    def test_a_failing_news_reader_does_not_stop_the_research(self):
        self.http(answer())                                                               # not the news form: refused
        self.key()
        self.key("news", "gemini")
        i = self.run_once()["ideas"][0]
        self.assertIn("News reading did not work", i["note"])
        self.assertEqual(i["decision"], "buy")

    def test_no_research_without_fresh_prices(self):
        self.http(answer())
        self.key()
        now = int(time.time()) + OFFSET
        self.write(market(tick_time=now - 7200))
        with self.assertRaisesRegex(ai.AiError, "closed"):
            self.desk.ask_research()
        self.write(market())
        os.utime(self.dir / "market.json", (NOW - 999, NOW - 999))
        with self.assertRaisesRegex(ai.AiError, "not connected"):
            self.desk.ask_research()

    def test_limit_per_day_and_schedule(self):
        self.http(answer())
        self.key()
        self.desk.step()
        self.assertEqual(self.desk.state()["ideas"], [])                                  # nothing by itself at first
        self.desk.set_schedule(1)
        self.desk.step()
        self.desk.step()
        self.assertEqual(len(self.desk.state()["ideas"]), 1)
        s = self.desk._settings()
        s["runs"] = [time.time()] * ai.MAX_RUNS_DAY
        self.desk._save(s)
        with self.assertRaisesRegex(ai.AiError, "limit"):
            self.desk.ask_research()

    def test_bad_ideas_are_refused(self):
        for bad in (dict(stop_loss=2605), dict(take_profit=2590), dict(take_profit=2601), dict(entry=2700, stop_loss=2690, take_profit=2720),
                    dict(stop_loss=2597.9), dict(stop_loss=2500, take_profit=2700), dict(decision="sell")):
            with self.subTest(bad):
                self.assertTrue(ai.check_idea(answer(**bad), market())["problem"])
        for bad in (dict(entry=float("nan")), dict(entry="2598"), dict(stop_loss=True)):
            with self.subTest(bad), self.assertRaises(ai.AiError):
                ai.check_idea(answer(**bad), market())
        self.assertIsNone(ai.check_idea(answer(decision="wait", entry=0, stop_loss=0, take_profit=0), market())["problem"])

    # ---- how an idea ends

    def play(self, *bars, **kw):
        idea = dict(dict(decision="buy", entry=98, sl=90, tp=110, result="waiting", checked=0, expires=3000, ended=None), **kw)
        ai.follow(idea, [[k * 300 + OFFSET, 100, hi, lo, 100] for k, (hi, lo) in enumerate(bars)], OFFSET, 1e9)
        return idea["result"]

    def test_follow(self):
        self.assertEqual(self.play((101, 99)), "waiting")
        self.assertEqual(self.play((101, 97)), "open")
        self.assertEqual(self.play((101, 97), (111, 99)), "tp")
        self.assertEqual(self.play((101, 97), (111, 89)), "sl")                            # both in one candle
        self.assertEqual(self.play((111, 97)), "open")                                    # target may be before the entry
        self.assertEqual(self.play((101, 89)), "sl")
        self.assertEqual(self.play((111, 99)), "missed")
        self.assertEqual(self.play(*[(101, 99)] * 12), "expired")
        self.assertEqual(self.play((103, 99), (103, 97), (103, 88), decision="sell", entry=102, sl=110, tp=90), "tp")
        self.assertEqual(self.play((101, 97), checked=-900), "unknown")

    # ---- automatic trading

    def test_only_a_demo_account_can_be_switched_on(self):
        for mode in ("real", "contest", None):
            self.status["account"]["trade_mode"] = mode
            with self.subTest(mode), self.assertRaisesRegex(ai.AiError, "demo"):
                self.desk.set_auto(True)
        self.status["account"]["trade_mode"] = "demo"
        self.online = False
        with self.assertRaises(ai.AiError):
            self.desk.set_auto(True)
        self.assertIsNone(self.desk.state()["auto"])

    def test_idea_goes_to_the_ea_and_its_answer_comes_back(self):
        self.http(answer())
        self.key()
        self.desk.set_auto(True)
        i = self.run_once()["ideas"][0]
        sent = dict(x.split("=") for x in (self.dir / "ai_idea.txt").read_text().split())
        self.assertEqual({k: sent[k] for k in ("id", "login", "symbol", "side", "entry", "sl", "tp")},
                         dict(id=i["id"], login="5", symbol="XAUUSD", side="buy", entry="2598.0", sl="2590.0", tp="2614.0"))
        self.status["ai"] = dict(id=i["id"], state="waiting", note="")
        self.desk.step()
        self.assertEqual(self.desk.state()["ideas"][0]["ea"]["state"], "waiting")
        self.desk.set_auto(False)
        self.assertEqual((self.dir / "ai_idea.txt").read_text(), "cancel=1\n")
        self.assertEqual(self.desk.state()["ideas"][0]["ea"]["state"], "cancelled")
        self.status["ai"]["state"] = "traded"                                             # the cancel came too late
        self.desk.step()
        self.assertEqual(self.desk.state()["ideas"][0]["ea"]["state"], "traded")

    def test_refused_ideas_and_waits_are_never_sent(self):
        self.key_and_auto()
        for bad in (dict(stop_loss=2605), dict(decision="wait")):
            self.http(answer(**bad))
            self.run_once()
            self.assertFalse((self.dir / "ai_idea.txt").exists())

    def key_and_auto(self):
        self.http(answer())
        self.key()
        self.desk.set_auto(True)

    def test_another_account_switches_it_off(self):
        self.key_and_auto()
        self.status["account"]["login"] = 6
        self.run_once()
        self.assertIsNone(self.desk.state()["auto"])
        self.assertFalse((self.dir / "ai_idea.txt").exists())


if __name__ == "__main__":
    unittest.main()
