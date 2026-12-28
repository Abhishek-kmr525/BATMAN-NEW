"""
Tests for the live news: reading the sources, bad answers, pacing and restart. No network is used.

    cd portal && ./.venv/bin/python -m unittest discover tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import news

NOW = 1_798_000_000
CALENDAR = json.dumps([
    {"title": "Final GDP q/q", "country": "USD", "date": "2026-12-23T08:30:00-05:00", "impact": "High", "forecast": "4.3%", "previous": "4.3%"},
    {"title": "Bank Holiday", "country": "USD", "date": "2026-12-25T00:00:00-05:00", "impact": "Holiday", "forecast": "", "previous": ""},
    {"title": "Small thing", "country": "USD", "date": "2026-12-22T08:30:00-05:00", "impact": "Low", "forecast": "", "previous": ""},
    {"title": "Loan Prime Rate", "country": "CNY", "date": "2026-12-20T20:00:00-05:00", "impact": "High", "forecast": "", "previous": ""},
]).encode()


def item(title, link="https://example.com/a", date="Wed, 23 Dec 2026 04:26:40 GMT"):
    return f"<item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate></item>"


def rss(*items):
    return f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>x</title>{"".join(items)}</channel></rss>'.encode()


class Parsing(unittest.TestCase):
    def test_calendar_keeps_important_us_events(self):
        gdp, holiday = news.parse_calendar(CALENDAR)
        self.assertEqual((gdp["title"], gdp["impact"], gdp["forecast"], gdp["at"]), ("Final GDP q/q", "high", "4.3%", 1798032600))
        self.assertEqual((holiday["impact"], holiday["day"]), ("holiday", "2026-12-25"))

    def test_calendar_refuses_the_limit_page(self):
        for raw in (b"<html>You've exceeded the limit</html>", b"[]", b"{}"):
            with self.assertRaises(ValueError):
                news.parse_calendar(raw)

    def test_topics(self):
        for title, want in (("Gold gains ground above $3,600 but hawkish Fed outlook remains", "gold"), ("XAU/USD slips", "gold"),
                            ("US Dollar shows signs of exhaustion", "usd"), ("Nothing but the FOMC Minutes", "usd"),
                            ("Goldman Sachs opens an office", None), ("Japanese Yen underperforms", None)):
            self.assertEqual(news.topic(title), want, title)

    def test_rss_skips_what_is_unsafe_or_unrelated(self):
        got = news.parse_rss(rss(item("Gold rises &amp; holds"), item("Gold x", "javascript:alert(1)"), item("Gold y", date="soon"),
                                 item("Fed and Bitcoin", "https://example.com/Cryptocurrency/b"), item("Yen")), "S")
        self.assertEqual([(h["title"], h["topic"], h["at"]) for h in got], [("Gold rises & holds", "gold", NOW)])
        with self.assertRaises(ValueError):
            news.parse_rss(b'<!DOCTYPE rss [<!ENTITY a "b">]><rss/>', "S")


class Updating(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.asked = []
        self.answers = {"calendar": CALENDAR, "investinglive": rss(item("Gold rises")), "fed": rss(item("FOMC statement", "https://example.com/f"))}
        p = mock.patch.object(news, "download", self.download)
        p.start()
        self.addCleanup(p.stop)

    def download(self, url):
        key = next(k for k, s in news.SOURCES.items() if s[1] == url)
        self.asked.append(key)
        if isinstance(self.answers[key], Exception):
            raise self.answers[key]
        return self.answers[key]

    def test_each_source_at_its_own_pace_also_after_a_restart(self):
        news.News(self.dir).update(NOW)
        self.assertEqual(self.asked, ["calendar", "investinglive", "fed"])
        n = news.News(self.dir)
        self.assertEqual((len(n.data["events"]), len(n.data["headlines"])), (2, 2))
        n.update(NOW + 60)
        self.assertEqual(len(self.asked), 3)
        n.update(NOW + 301)
        self.assertEqual(self.asked[3:], ["investinglive"])

    def test_a_dead_source_keeps_the_old_news_and_waits(self):
        n = news.News(self.dir)
        n.update(NOW)
        self.answers["calendar"] = OSError("down")
        n.update(NOW + 3601)
        self.assertEqual(len(n.data["events"]), 2)
        self.assertIn("down", n.data["read"]["calendar"]["error"])
        self.asked.clear()
        n.update(NOW + 3700)
        self.assertNotIn("calendar", self.asked)

    def test_refresh_now_reads_early_but_not_too_often(self):
        n = news.News(self.dir)
        n.update(NOW)
        self.assertEqual(set(n.update(NOW + 10, force=True).values()), {"fresh"})
        self.assertEqual(n.update(NOW + 60, force=True), {"calendar": "fresh", "investinglive": "ok", "fed": "ok"})
        self.answers["calendar"] = OSError("down")
        self.assertEqual(n.update(NOW + 301, force=True)["calendar"], "failed")
        self.asked.clear()
        self.assertEqual(n.update(NOW + 400, force=True)["calendar"], "failed")
        self.assertNotIn("calendar", self.asked)

    def test_old_headlines_go_and_doubles_merge(self):
        n = news.News(self.dir)
        n.update(NOW)
        n.update(NOW + 1000)
        self.assertEqual(len(n.data["headlines"]), 2)
        self.answers.update(investinglive=rss(), fed=rss())
        n.update(NOW + news.KEEP_HEADLINES_SEC + 1)
        self.assertEqual(n.data["headlines"], [])

    def test_public_marks_late_sources_and_a_damaged_file_is_ignored(self):
        Path(self.dir, "news.json").write_text("{broken")
        n = news.News(self.dir)
        self.assertTrue(all(s["late"] for s in n.public()["sources"]))
        n.update()
        self.assertFalse(any(s["late"] for s in n.public()["sources"]))


if __name__ == "__main__":
    unittest.main()
