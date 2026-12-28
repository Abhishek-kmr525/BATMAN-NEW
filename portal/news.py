"""
Live news for the portal: this week's big US events and headlines that move gold.

A background thread (started by server.py) reads each source at its own pace and keeps the result in
memory and in <store>/news.json, so a restart neither loses the news nor asks the sources again too early.
When a source does not answer, the last good news stays and the page is told how old it is.

Sources, all free and without an account or key:
    Forex Factory   weekly calendar export (updated once an hour, at most 2 downloads in 5 minutes)
    investingLive   RSS headlines (its terms allow personal use only)
    Federal Reserve RSS of monetary policy press releases
The news is for the person who runs this portal: keep it behind the passcode, do not publish it.

This only shows news. It does not change how the EA trades.
"""

import datetime as dt
import json
import os
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

MAX_BYTES = 3_000_000
KEEP_HEADLINES_SEC = 4 * 86400        # feeds drop old items quickly; keep them over a weekend
MAX_HEADLINES = 60
RETRY_SEC = 600                       # after a failed read
# "Refresh now" reads a source again only this long after the last try; Forex Factory allows 2 downloads in 5 minutes
MIN_GAP_SEC = {"calendar": 300}
MIN_GAP_DEFAULT = 30
# some sites refuse Python's default name
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; rss-reader)", "Accept": "application/json, application/xml, text/xml, */*"}

GOLD = re.compile(r"\b(gold|xau(/?usd)?|bullion|precious metals?)\b", re.I)
DOLLAR = re.compile(r"\b(fed|fomc|federal reserve|us dollar|usd|dollar index|dxy|greenback|treasury|treasuries|us yields?|"
                    r"nonfarm|payrolls?|nfp|jobless claims|us (cpi|ppi|pce|gdp|inflation|jobs|economy|tariffs?)|pce|consumer sentiment|durable goods|ism)\b", re.I)


def topic(title):
    """What a headline is about: gold, usd, or None when it does not matter for XAUUSD."""
    return "gold" if GOLD.search(title) else "usd" if DOLLAR.search(title) else None


# ---------------------------------------------------------------- reading the sources

def parse_calendar(raw):
    """Forex Factory's weekly export -> US events with high or medium impact, and US bank holidays."""
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows:
        raise ValueError("empty calendar")
    out = []
    for r in rows:
        if r["country"] != "USD" or r["impact"] not in ("High", "Medium", "Holiday"):
            continue
        out.append(dict(at=int(dt.datetime.fromisoformat(r["date"]).timestamp()), day=r["date"][:10], title=str(r["title"]),
                        impact=r["impact"].lower(), forecast=str(r.get("forecast") or ""), previous=str(r.get("previous") or "")))
    return sorted(out, key=lambda e: e["at"])


def parse_rss(raw, source, fixed_topic=None):
    """RSS -> headlines about gold or the dollar. With `fixed_topic` every item counts."""
    if b"<!DOCTYPE" in raw[:2000].upper():           # RSS has none: this is an error page, or entity tricks
        raise ValueError("not an RSS feed")
    root = ET.fromstring(raw)
    if root.tag != "rss":
        raise ValueError("not an RSS feed")
    out = []
    for item in root.iter("item"):
        title, url = (" ".join((item.findtext(k) or "").split()) for k in ("title", "link"))
        about = fixed_topic or (None if re.search("/crypto(currency|currencies)/", url, re.I) else topic(title))
        try:
            at = int(parsedate_to_datetime(item.findtext("pubDate") or "").timestamp())
        except (TypeError, ValueError):
            continue
        if about and title and url.startswith("https://"):
            out.append(dict(at=at, title=title[:300], url=url, source=source, topic=about))
    return out


# key -> name on the page, address, seconds between reads, parser
SOURCES = {
    "calendar": ("Forex Factory", "https://nfs.faireconomy.media/ff_calendar_thisweek.json", 3600, parse_calendar),
    "investinglive": ("investingLive", "https://investinglive.com/feed", 300, lambda raw: parse_rss(raw, "investingLive")),
    "fed": ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_monetary.xml", 900,
            lambda raw: parse_rss(raw, "Federal Reserve", "usd")),
}


def download(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=20) as r:
        raw = r.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("answer too large")
    return raw


# ---------------------------------------------------------------- the news

class News:
    def __init__(self, folder):
        self.file = Path(folder) / "news.json"
        self.lock = threading.Lock()
        self.reading = threading.Lock()              # the thread and the button must not read at the same time
        self.data = {"events": [], "headlines": [], "read": {}}      # read: source -> {ok_at, tried_at, next_at, error}
        try:
            saved = json.loads(self.file.read_text(encoding="utf-8"))
            self.data = {k: type(v)(saved[k]) for k, v in self.data.items()}
        except (OSError, ValueError, KeyError, TypeError):
            pass                                     # first start, or a damaged file: read everything again

    def _save(self):
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data), encoding="utf-8")
            os.replace(tmp, self.file)
        except OSError:
            pass                                     # the news still works from memory

    def update(self, now=None, force=False):
        """Read every source that is due, or with `force` every one that was not just tried.
        Returns source -> ok, failed or fresh (not read again)."""
        with self.reading:
            return self._update(now, force)

    def _update(self, now, force):
        result = {}
        for key, (_, url, every, parse) in SOURCES.items():
            t = time.time() if now is None else now
            was = self.data["read"].get(key, {})
            if force:
                wait = 0 <= t - was.get("tried_at", 0) < MIN_GAP_SEC.get(key, MIN_GAP_DEFAULT)
            else:
                wait = t < was.get("next_at", 0) <= t + every + RETRY_SEC       # the second part: a clock that was set back
            if wait:
                result[key] = "fresh" if not was.get("error") else "failed"
                continue
            try:
                items, error = parse(download(url)), None
            except Exception as e:                   # one bad source must not stop the others
                items, error = None, f"{type(e).__name__}: {e}"[:200]
            with self.lock:
                if items is None:
                    self.data["read"][key] = dict(was, tried_at=t, next_at=t + RETRY_SEC, error=error)
                else:
                    self.data["read"][key] = dict(ok_at=t, tried_at=t, next_at=t + every, error=None)
                    if key == "calendar":
                        self.data["events"] = items
                    else:
                        self._add_headlines(items, t)
                self._save()
            result[key] = "ok" if items is not None else "failed"
        return result

    def _add_headlines(self, items, now):
        by_url = {h["url"]: h for h in self.data["headlines"] + items}       # a corrected title replaces the old one
        fresh = [h for h in by_url.values() if now - KEEP_HEADLINES_SEC < h["at"] < now + 3600]
        self.data["headlines"] = sorted(fresh, key=lambda h: h["at"], reverse=True)[:MAX_HEADLINES]

    def public(self):
        """What the page gets. A source is late when it missed three reads in a row."""
        with self.lock:
            read, now = self.data["read"], time.time()
            sources = []
            for key, (name, _, every, _) in SOURCES.items():
                ok_at = read.get(key, {}).get("ok_at")
                sources.append(dict(key=key, name=name, ok_at=ok_at, late=not ok_at or now - ok_at > 3 * max(every, RETRY_SEC)))
            return dict(events=list(self.data["events"]), headlines=list(self.data["headlines"]), sources=sources)

    def start(self):
        def loop():
            while True:
                try:
                    self.update()
                except Exception as e:               # keep the thread alive
                    print(f"news: {e}", flush=True)
                time.sleep(30)
        threading.Thread(target=loop, daemon=True, name="news").start()
