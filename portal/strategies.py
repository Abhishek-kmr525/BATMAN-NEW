"""
Saved strategies for the BATMAN portal.

A strategy is a named set of BatmanGold EA inputs (entry, exit, position size,
guards, session) plus the symbol and timeframes it is meant for. This module
owns the list of settings (FIELDS), validation, storage and the translation
into MT5 tester inputs. It knows nothing about HTTP; server.py does that.

Three JSON files are kept in the store folder (git-ignored, never published):
    strategies.json   the strategies as they are now
    runs.json         backtest tag -> the exact strategy version that was run,
                      so old results stay correct after an edit or delete
    presets.json      which built-in strategies (PRESETS) were already added,
                      so a deleted one does not come back
"""

import json
import math
import os
import secrets
import threading
import time
from pathlib import Path

MAX_STRATEGIES = 200

# Entry rules: the numbers of ENUM_STRATEGY in BatmanGold.mq5
EMA, RIZZY, SCALP = 0, 1, 2

# MT5's number (ENUM_TIMEFRAMES) and the minutes of each timeframe
MT5_TF = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 16385, "H4": 16388, "D1": 16408}
TF_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}

# One row per editable EA input. `input` is the name in BatmanGold.mq5 and the
# defaults are the EA's own. `show_if` only affects the form: the value (or
# one of the values) other settings must have for this one to matter.
FIELDS = [
    dict(key="entry", input="InpStrategy", group="Entry", label="Entry rule", type="choice", default=EMA,
         options=[[EMA, "EMA crossover"], [RIZZY, "Little Rizzy"], [SCALP, "Gold Scalper"]]),
    dict(key="fast_ema", input="InpFastEMA", group="Entry", label="Fast EMA", type="int", default=20, min=2, max=500,
         show_if=dict(entry=[EMA, SCALP])),
    dict(key="slow_ema", input="InpSlowEMA", group="Entry", label="Slow EMA", type="int", default=50, min=3, max=1000,
         show_if=dict(entry=[EMA, SCALP])),
    dict(key="bias_tf", input="InpScBiasTF", group="Entry", label="Trend timeframe (for the EMAs)", type="choice", default=MT5_TF["M5"],
         options=[[MT5_TF[t], t] for t in ("M1", "M5", "M15", "M30", "H1")], show_if=dict(entry=SCALP)),
    dict(key="body_atr", input="InpScBodyATR", group="Entry", label="Signal candle body (× ATR)", type="float", default=0.55, min=0, max=10,
         show_if=dict(entry=SCALP)),
    dict(key="range_atr", input="InpScRangeATR", group="Entry", label="Signal candle high-low (× ATR)", type="float", default=0.75, min=0, max=10,
         show_if=dict(entry=SCALP)),
    dict(key="spread_atr", input="InpScSpreadATR", group="Entry", label="Max spread (× ATR)", type="float", default=0.12, min=0.01, max=5,
         show_if=dict(entry=SCALP)),
    dict(key="max_entries", input="InpScMaxEntries", group="Entry", label="Max entries in one basket", type="int", default=8, min=1, max=30,
         show_if=dict(entry=SCALP)),
    dict(key="entry_gap_sec", input="InpScGapSec", group="Entry", label="Seconds between entries", type="int", default=15, min=1, max=3600,
         show_if=dict(entry=SCALP)),
    dict(key="add_atr", input="InpScAddATR", group="Entry", label="Add after a move of (× ATR)", type="float", default=0.2, min=0, max=10,
         show_if=dict(entry=SCALP)),
    dict(key="bb_period", input="InpBBPeriod", group="Entry", label="Bollinger middle line", type="int", default=20, min=2, max=500,
         show_if=dict(entry=RIZZY)),
    dict(key="pivot_bars", input="InpPivotBars", group="Entry", label="Swing: bars on each side", type="int", default=5, min=1, max=50,
         show_if=dict(entry=RIZZY)),
    dict(key="risk_in_swing", input="InpRiskInSwing", group="Entry", label="Skip if stop is wider than the swing", type="bool", default=True,
         show_if=dict(entry=RIZZY)),
    dict(key="atr_period", input="InpATRPeriod", group="Exit", label="ATR period", type="int", default=14, min=2, max=200,
         show_if=dict(entry=[EMA, SCALP])),
    dict(key="sl_atr_mult", input="InpSLATRMult", group="Exit", label="Stop-loss (× ATR)", type="float", default=1.5, min=0.1, max=20,
         show_if=dict(entry=[EMA, SCALP])),
    dict(key="basket_stop_pct", input="InpScStopPct", group="Exit", label="Basket stop (% of active capital)", type="float", default=1.5, min=0.05, max=10,
         show_if=dict(entry=SCALP)),
    dict(key="basket_target_pct", input="InpScTargetPct", group="Exit", label="Basket target (% of active capital)", type="float", default=1.0, min=0.05, max=20,
         show_if=dict(entry=SCALP)),
    dict(key="trail_start_pct", input="InpScTrailPct", group="Exit", label="Protect profit from (% of active capital)", type="float", default=0.6, min=0.01, max=20,
         show_if=dict(entry=SCALP)),
    dict(key="trail_give_pct", input="InpScGivePct", group="Exit", label="Close after giving back (% of active capital)", type="float", default=0.3, min=0.01, max=20,
         show_if=dict(entry=SCALP)),
    dict(key="basket_minutes", input="InpScMaxMinutes", group="Exit", label="Close basket after minutes (0 = never)", type="int", default=30, min=0, max=1440,
         show_if=dict(entry=SCALP)),
    dict(key="trend_exit", input="InpScTrendExit", group="Exit", label="Close when the trend turns", type="bool", default=True,
         show_if=dict(entry=SCALP)),
    dict(key="rr", input="InpRR", group="Exit", label="Take-profit (× stop)", type="float", default=2.0, min=0.1, max=20,
         show_if=dict(entry=EMA)),
    dict(key="early_exit", input="InpEarlyExit", group="Exit", label="Early exit", type="bool", default=True,
         show_if=dict(entry=RIZZY)),
    dict(key="early_exit_pct", input="InpEarlyExitPct", group="Exit", label="Early exit at % of full target", type="float", default=50, min=1, max=100,
         show_if=dict(entry=RIZZY, early_exit=True)),
    dict(key="custom_rr", input="InpCustomRR", group="Exit", label="Target from risk:reward (off = swing size)", type="bool", default=False,
         show_if=dict(entry=RIZZY)),
    dict(key="rizzy_rr", input="InpRizzyRR", group="Exit", label="Full target (× stop)", type="float", default=2.0, min=0.1, max=20,
         show_if=dict(entry=RIZZY, custom_rr=True)),
    dict(key="use_fixed_lot", input="InpUseFixedLot", group="Position size", label="Fixed lot size", type="bool", default=True,
         show_if=dict(entry=[EMA, RIZZY])),
    dict(key="fixed_lot", input="InpFixedLot", group="Position size", label="Lot size", type="float", default=0.10, min=0.01, max=100,
         show_if=dict(entry=[EMA, RIZZY], use_fixed_lot=True)),
    dict(key="risk_pct", input="InpRiskPct", group="Position size", label="Risk per trade %", type="float", default=0.5, min=0.01, max=5,
         show_if=dict(entry=[EMA, RIZZY], use_fixed_lot=False)),
    dict(key="active_pct", input="InpScActivePct", group="Position size", label="Active capital (% of balance)", type="float", default=50, min=1, max=100,
         show_if=dict(entry=SCALP)),
    dict(key="entry_pct", input="InpScEntryPct", group="Position size", label="Margin per entry (% of active capital)", type="float", default=1.0, min=0.01, max=100,
         show_if=dict(entry=SCALP)),
    dict(key="basket_pct", input="InpScBasketPct", group="Position size", label="Margin per basket (% of active capital)", type="float", default=8.0, min=0.01, max=100,
         show_if=dict(entry=SCALP)),
    dict(key="max_risk_pct", input="InpMaxRiskPct", group="Position size", label="Max risk of a trade or basket %", type="float", default=1.0, min=0.01, max=5),
    dict(key="max_lot", input="InpMaxLot", group="Position size", label="Maximum lot (scalper: whole basket)", type="float", default=1.0, min=0.01, max=100),
    dict(key="max_trades_day", input="InpMaxTradesDay", group="Guards", label="Max trades per day (scalper: baskets)", type="int", default=3, min=1, max=100),
    dict(key="daily_stop_pct", input="InpDailyStopPct", group="Guards", label="Daily stop %", type="float", default=3.0, min=0.1, max=5),
    dict(key="max_stop_pct", input="InpMaxStopPct", group="Guards", label="Total drawdown stop %", type="float", default=8.0, min=0.1, max=10),
    dict(key="start_hour", input="InpStartHour", group="Session (server time)", label="Start hour", type="int", default=9, min=0, max=23),
    dict(key="end_hour", input="InpEndHour", group="Session (server time)", label="End hour", type="int", default=20, min=1, max=24),
    dict(key="friday_close_hour", input="InpFridayCloseHour", group="Session (server time)", label="Friday close hour", type="int", default=21, min=0, max=24),
    dict(key="save_prices", input="InpSavePrices", group="Backtest", label="Save the prices of a test for analysis", type="bool", default=False),
]
DEFAULT_PARAMS = {f["key"]: f["default"] for f in FIELDS}

# Strategies that come with the portal. Each is added to the user's list once.
PRESETS = {
    "ema": dict(name="EMA crossover", description="The EA's default settings: EMA 20/50 cross, ATR stop, 2R target.",
                symbol="XAUUSD", timeframes=["M15"], params=DEFAULT_PARAMS),
    # Sized by risk: the stop is a swing high/low, so its distance differs a lot from trade to trade
    "little-rizzy": dict(name="Little Rizzy", description="Close crosses the Bollinger middle line. Stop at the last swing, exit at 50% of the swing size.",
                         symbol="XAUUSD", timeframes=["M15"], params=dict(DEFAULT_PARAMS, entry=RIZZY, use_fixed_lot=False)),
    "gold-scalper": dict(name="Gold Scalper", description="Many very small entries with a fast move, closed together as one basket. A full basket can lose at most 0.75% of the balance at its stops.",
                         symbol="XAUUSD", timeframes=["M1"],
                         params=dict(DEFAULT_PARAMS, entry=SCALP, fast_ema=9, slow_ema=21, sl_atr_mult=5.0, max_lot=2.0, max_trades_day=20)),
}


class StrategyError(ValueError):
    """The submitted strategy is not valid; the message is shown to the user."""


def _clean_value(field, raw):
    """One setting as the right Python type, inside its allowed range."""
    label = field["label"]
    if field["type"] == "bool":
        if not isinstance(raw, bool):
            raise StrategyError(f"{label} must be on or off")
        return raw
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        raise StrategyError(f"{label} must be a number")
    if field["type"] == "choice":
        if raw not in [value for value, _ in field["options"]]:
            raise StrategyError(f"{label} is not one of the choices")
        return int(raw)
    if field["type"] == "int":
        if raw != int(raw):
            raise StrategyError(f"{label} must be a whole number")
        value = int(raw)
    else:
        value = round(float(raw), 2)       # what the form offers, and enough for every input
    if not field["min"] <= value <= field["max"]:
        raise StrategyError(f"{label} must be between {field['min']} and {field['max']}")
    return value


def clean_params(raw):
    """All settings, validated one by one and against each other. Missing ones get the EA default."""
    if not isinstance(raw, dict):
        raise StrategyError("Settings are missing")
    p = {f["key"]: _clean_value(f, raw.get(f["key"], f["default"])) for f in FIELDS}
    if p["entry"] in (EMA, SCALP) and p["fast_ema"] >= p["slow_ema"]:
        raise StrategyError("Fast EMA must be smaller than Slow EMA")
    if p["start_hour"] >= p["end_hour"]:
        raise StrategyError("Start hour must be before End hour")
    if p["daily_stop_pct"] > p["max_stop_pct"]:
        raise StrategyError("Daily stop cannot be larger than the total drawdown stop")
    if p["entry"] == SCALP:                # sizes a basket, not a trade
        if p["active_pct"] * p["basket_stop_pct"] / 100 > p["max_risk_pct"]:
            raise StrategyError("The basket stop is larger than the max risk of a basket")
        if p["entry_pct"] > p["basket_pct"]:
            raise StrategyError("Margin per entry cannot be larger than margin per basket")
        return p
    if p["use_fixed_lot"] and p["fixed_lot"] > p["max_lot"]:
        raise StrategyError("Lot size cannot be larger than Maximum lot")
    if not p["use_fixed_lot"] and p["risk_pct"] > p["max_risk_pct"]:
        raise StrategyError("Risk per trade cannot be larger than the risk at which trades are skipped")
    return p


def check_timeframes(params, timeframes):
    """The scalper reads its trend from a timeframe that must not be shorter than the one it trades."""
    if params["entry"] != SCALP:
        return
    trend = next(t for t, n in MT5_TF.items() if n == params["bias_tf"])
    if any(TF_MINUTES[t] > TF_MINUTES[trend] for t in timeframes):
        raise StrategyError(f"Gold Scalper reads the trend from {trend}, so it can only trade on {trend} or shorter")


def tester_inputs(params):
    """`Name=value` lines for the [TesterInputs] section. Every input is always
    written, so a run never picks up values left over from an earlier test."""
    def text(v):
        return ("true" if v else "false") if isinstance(v, bool) else f"{v:g}"
    return [f"{f['input']}={text(params[f['key']])}" for f in FIELDS]


class StrategyStore:
    """Thread-safe storage of strategies and of which strategy each backtest used."""

    def __init__(self, folder, timeframes, symbol_re):
        self.file = Path(folder) / "strategies.json"
        self.runs_file = Path(folder) / "runs.json"
        self.presets_file = Path(folder) / "presets.json"
        self.timeframes = list(timeframes)
        self.symbol_re = symbol_re
        self.lock = threading.RLock()

    # ---- files

    @staticmethod
    def _read(path, empty):
        """A missing file is an empty store. A damaged one raises, so that the
        next save cannot silently replace the user's strategies."""
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty

    @staticmethod
    def _write(path, data):
        """Write to a temporary file first, so a crash never leaves half a file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def _load(self):
        items = self._read(self.file, None)
        # A list without presets.json is from before that file existed and had only the EMA preset
        added = self._read(self.presets_file, [] if items is None else ["ema"])
        items = items or []
        for s in items:                    # settings that are newer than the saved strategy
            s["params"] = {**DEFAULT_PARAMS, **s["params"]}
        missing = [k for k in PRESETS if k not in added]
        if missing:
            names = {s["name"].casefold() for s in items}
            items += [self._new(PRESETS[k]) for k in missing if PRESETS[k]["name"].casefold() not in names]
            self._write(self.file, items)
            self._write(self.presets_file, added + missing)
        return items

    # ---- validation

    def _clean(self, raw, others):
        if not isinstance(raw, dict):
            raise StrategyError("Nothing to save")
        name = " ".join(str(raw.get("name") or "").split())
        if not 1 <= len(name) <= 60:
            raise StrategyError("Name must be 1 to 60 characters")
        if any(o["name"].casefold() == name.casefold() for o in others):
            raise StrategyError("Another strategy already has this name")
        description = str(raw.get("description") or "").strip()
        if len(description) > 500:
            raise StrategyError("Notes can be at most 500 characters")
        symbol = str(raw.get("symbol") or "").strip()
        if not self.symbol_re.match(symbol):
            raise StrategyError("Invalid symbol")
        tfs = raw.get("timeframes")
        if not isinstance(tfs, list) or not tfs or any(t not in self.timeframes for t in tfs):
            raise StrategyError("Pick one or more timeframes")
        params = clean_params(raw.get("params"))
        check_timeframes(params, tfs)
        return dict(name=name, description=description, symbol=symbol,
                    timeframes=[t for t in self.timeframes if t in tfs], params=params)

    def _new(self, raw, others=()):
        now = time.time()
        return dict(id=secrets.token_hex(4), version=1, created_at=now, updated_at=now, **self._clean(raw, others))

    # ---- strategies

    def list(self):
        with self.lock:
            return self._load()

    def get(self, sid):
        return next((s for s in self.list() if s["id"] == sid), None)

    def create(self, raw):
        with self.lock:
            items = self._load()
            if len(items) >= MAX_STRATEGIES:
                raise StrategyError(f"At most {MAX_STRATEGIES} strategies")
            s = self._new(raw, items)
            self._write(self.file, items + [s])
            return s

    def update(self, sid, raw):
        """Save an edit. The version goes up only when something that affects trading changed."""
        with self.lock:
            items = self._load()
            s = next((x for x in items if x["id"] == sid), None)
            if s is None:
                return None
            new = self._clean(raw, [x for x in items if x["id"] != sid])
            if any(new[k] != s[k] for k in ("symbol", "timeframes", "params")):
                s["version"] += 1
            s.update(new, updated_at=time.time())
            self._write(self.file, items)
            return s

    def delete(self, sid):
        with self.lock:
            items = self._load()
            left = [s for s in items if s["id"] != sid]
            if len(left) == len(items):
                return False
            self._write(self.file, left)
            return True

    # ---- backtest runs

    @staticmethod
    def snapshot(strategy):
        return {k: strategy[k] for k in ("id", "name", "version", "params")}

    def record_runs(self, tags, snapshot):
        with self.lock:
            runs = self._read(self.runs_file, {})
            runs.update({t: snapshot for t in tags})
            self._write(self.runs_file, runs)

    def runs(self):
        with self.lock:
            return self._read(self.runs_file, {})
