"""
Live gold order flow for the portal: how much gold was bought and how much was sold, minute by minute.

"Bought" means the buyer was in a hurry and took the seller's price; "sold" is the other way round.
MT5 has no such numbers for XAUUSD, so they come from another gold market: Binance's gold futures (XAUUSDT).
Its price moves closely with XAUUSD, but it is not the broker's and not the COMEX volume.

Source: Binance's public 1-minute candles, which hold the total and the bought volume. Free, no account or key.
It is read only while somebody looks at the page, at most once every READ_SEC seconds.
For the person who runs this portal: keep it behind the passcode, do not publish it.

This only shows numbers. It places no trades and does not change how the EA trades.
"""

import json
import threading
import time
import urllib.error
import urllib.request

URL = "https://fapi.binance.com/fapi/v1/klines?symbol=XAUUSDT&interval=1m&limit=240"
READ_SEC = 5
RETRY_SEC = 30                  # after a failed read
BLOCKED_SEC = 900               # after Binance refused us (place not allowed, or too many requests)
LATE_SEC = 180                  # numbers older than this are not "now"
MAX_BYTES = 1_000_000


def parse(raw):
    """Binance candles -> one row per minute, oldest first: at (Unix seconds), price, bought and sold (ounces)."""
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows:
        raise ValueError("no candles")
    out = []
    for r in rows:
        total, bought = float(r[5]), float(r[9])
        if not 0 <= bought <= total:
            raise ValueError("unexpected candle")
        out.append(dict(at=int(r[0]) // 1000, price=float(r[4]), bought=round(bought, 3), sold=round(total - bought, 3)))
    return out


def download():
    with urllib.request.urlopen(urllib.request.Request(URL, headers={"Accept": "application/json"}), timeout=8) as r:
        raw = r.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("answer too large")
    return raw


class Flow:
    def __init__(self):
        self.reading = threading.Lock()              # one read at a time; other requests get the last numbers
        self.data = dict(minutes=[], ok_at=None, problem=None)
        self.next_at = 0

    def _read(self):
        try:
            self.data = dict(minutes=parse(download()), ok_at=time.time(), problem=None)
            wait = READ_SEC
        except urllib.error.HTTPError as e:
            refused = e.code in (403, 418, 429, 451)
            self.data = dict(self.data, problem="refused" if refused else "no_answer")
            wait = BLOCKED_SEC if refused else RETRY_SEC
            try:
                wait = max(wait, int(e.headers.get("Retry-After", 0)))
            except (TypeError, ValueError):
                pass
            print(f"order flow: HTTP {e.code}", flush=True)
        except Exception as e:                       # no network, or an answer we cannot read
            self.data = dict(self.data, problem="no_answer")
            wait = RETRY_SEC
            print(f"order flow: {type(e).__name__}: {e}"[:200], flush=True)
        self.next_at = time.monotonic() + wait

    def public(self):
        """What the page gets. `late` means the numbers are too old to call them live."""
        if time.monotonic() >= self.next_at and self.reading.acquire(blocking=False):
            try:
                if time.monotonic() >= self.next_at:
                    self._read()
            finally:
                self.reading.release()
        d = self.data
        newest = d["minutes"][-1]["at"] if d["minutes"] else 0
        return dict(d, late=time.time() - newest > LATE_SEC)
