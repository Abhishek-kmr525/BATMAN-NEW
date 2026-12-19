"""
BATMAN portal - local web server.

Runs on the same Mac/PC as MetaTrader 5. Reads the files that the
BatmanGold EA writes into MT5's "Common/Files/batman" folder and serves
a passcode-protected dashboard on http://127.0.0.1:8050

    python3 portal/server.py

Environment variables (all optional):
    BATMAN_DATA_DIR   full path to the ".../Common/Files/batman" folder
                      (auto-detected on macOS and Windows if not set)
    BATMAN_PORT       port, default 8050
    BATMAN_HOST       bind address, default 127.0.0.1 (this computer only)
"""

import csv
import glob
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory, session

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
STATIC = ROOT / "static"
SECRET_FILE = ROOT / ".passcode.json"          # git-ignored
REPO_RESULTS = REPO / "results"

STALE_AFTER_SEC = 15          # live status older than this = EA offline
SESSION_HOURS = 12
MAX_FAILS = 5                 # wrong passcodes before a lockout
LOCK_SECONDS = 60             # first lockout length; doubles each time

app = Flask(__name__, static_folder=None)


# ---------------------------------------------------------------- passcode

def _load_secret():
    if SECRET_FILE.exists():
        return json.loads(SECRET_FILE.read_text())
    data = {"session_key": secrets.token_hex(32)}
    _save_secret(data)
    return data


def _save_secret(data):
    SECRET_FILE.write_text(json.dumps(data))
    try:
        os.chmod(SECRET_FILE, 0o600)
    except OSError:
        pass


def _hash(code, salt):
    return hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(salt), 200_000).hex()


SECRET = _load_secret()
app.secret_key = SECRET["session_key"]
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                  PERMANENT_SESSION_LIFETIME=SESSION_HOURS * 3600)

LOCK = {"fails": 0, "until": 0.0, "level": 0}


def _authed():
    return session.get("ok") is True and session.get("v") == SECRET.get("salt")


@app.before_request
def guard():
    p = request.path
    if p.startswith("/api/") and not p.startswith("/api/auth/") and not _authed():
        abort(401)


@app.get("/api/auth/state")
def auth_state():
    return jsonify(has_passcode="hash" in SECRET, authed=_authed(),
                   locked_for=max(0, int(LOCK["until"] - time.time())))


@app.post("/api/auth/setup")
def auth_setup():
    if "hash" in SECRET:
        abort(409)
    code = str((request.get_json(silent=True) or {}).get("code", ""))
    if len(code) != 4 or not code.isdigit():
        return jsonify(ok=False, error="4 digits needed"), 400
    salt = secrets.token_hex(16)
    SECRET.update(salt=salt, hash=_hash(code, salt))
    _save_secret(SECRET)
    session.permanent = True
    session.update(ok=True, v=salt)
    return jsonify(ok=True)


@app.post("/api/auth/login")
def auth_login():
    now = time.time()
    if now < LOCK["until"]:
        return jsonify(ok=False, locked_for=int(LOCK["until"] - now)), 429
    if "hash" not in SECRET:
        abort(409)
    code = str((request.get_json(silent=True) or {}).get("code", ""))
    if len(code) == 4 and code.isdigit() and hmac.compare_digest(_hash(code, SECRET["salt"]), SECRET["hash"]):
        LOCK.update(fails=0, level=0)
        session.permanent = True
        session.update(ok=True, v=SECRET["salt"])
        return jsonify(ok=True)
    LOCK["fails"] += 1
    left = MAX_FAILS - LOCK["fails"]
    if left <= 0:
        LOCK["until"] = now + LOCK_SECONDS * (2 ** LOCK["level"])
        LOCK.update(fails=0, level=LOCK["level"] + 1)
        return jsonify(ok=False, locked_for=int(LOCK["until"] - now)), 429
    return jsonify(ok=False, tries_left=left), 401


@app.post("/api/auth/logout")
def auth_logout():
    session.clear()
    return jsonify(ok=True)


# ---------------------------------------------------------------- data dir

_COMMON = "drive_c/users/*/AppData/Roaming/MetaQuotes/Terminal/Common/Files"
_CANDIDATE_GLOBS = [
    f"~/Library/Application Support/net.metaquotes.wine.metatrader5/{_COMMON}",
    f"~/Library/Application Support/*/{_COMMON}",
    f"~/Library/Application Support/*/*/*/{_COMMON}",
    f"~/.wine/{_COMMON}",
    "~/AppData/Roaming/MetaQuotes/Terminal/Common/Files",            # Windows
]
_dir_cache = {"t": 0.0, "dir": None}


def data_dir():
    env = os.environ.get("BATMAN_DATA_DIR")
    if env:
        return Path(env).expanduser()
    if time.time() - _dir_cache["t"] < 30 and _dir_cache["dir"]:
        return _dir_cache["dir"]
    found = []
    for g in _CANDIDATE_GLOBS:
        for p in glob.glob(os.path.expanduser(g)):
            found.append(Path(p) / "batman")
    with_data = [p for p in found if p.exists()]
    pick = max(with_data, key=lambda p: p.stat().st_mtime) if with_data else (found[0] if found else None)
    _dir_cache.update(t=time.time(), dir=pick)
    return pick


# ---------------------------------------------------------------- readers

def read_json(path):
    for _ in range(3):                       # the EA may be mid-write
        try:
            return json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            time.sleep(0.05)
    return None


def read_csv(path, limit=None):
    try:
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return []
    return rows[-limit:] if limit else rows


def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def trade_stats(trades):
    pnl = [num(t.get("pnl")) for t in trades]
    wins = [p for p in pnl if p > 0]
    losses = [-p for p in pnl if p <= 0]
    gl = sum(losses)
    return {
        "trades": len(pnl),
        "net_profit": round(sum(pnl), 2),
        "win_rate": round(len(wins) / len(pnl) * 100, 2) if pnl else 0,
        "profit_factor": round(sum(wins) / gl, 2) if gl > 0 else (999 if wins else 0),
        "avg_win": round(sum(wins) / len(wins), 2) if wins else 0,
        "avg_loss": round(gl / len(losses), 2) if losses else 0,
        "avg_r": round(sum(num(t.get("r_multiple")) for t in trades) / len(trades), 2) if trades else 0,
    }


def downsample(rows, n=1500):
    if len(rows) <= n:
        return rows
    step = len(rows) / n
    return [rows[int(i * step)] for i in range(n)] + [rows[-1]]


# ---------------------------------------------------------------- live

def live_dir():
    d = data_dir()
    return d / "live" if d else None


def live_status():
    d = live_dir()
    out = {"data_dir": str(data_dir()) if data_dir() else None, "found": False, "online": False}
    if not d:
        return out
    f = d / "status.json"
    if not f.exists():
        return out
    st = read_json(f)
    age = time.time() - f.stat().st_mtime
    out.update(found=True, age_sec=round(age, 1), online=bool(st) and age < STALE_AFTER_SEC and st.get("state") != "stopped", status=st)
    return out


@app.get("/api/live")
def api_live():
    return jsonify(live_status())


@app.get("/api/live/equity")
def api_live_equity():
    d = live_dir()
    rows = read_csv(d / "equity.csv") if d else []
    return jsonify(downsample(rows))


@app.get("/api/live/trades")
def api_live_trades():
    d = live_dir()
    rows = read_csv(d / "trades.csv") if d else []
    return jsonify(trades=rows[-300:][::-1], stats=trade_stats(rows))


@app.post("/api/live/command")
def api_live_command():
    cmd = str((request.get_json(silent=True) or {}).get("cmd", "")).upper()
    if cmd not in {"PAUSE", "RESUME", "CLOSEALL", "RESETSTOP"}:
        abort(400)
    d = live_dir()
    if not d or not d.exists():
        return jsonify(ok=False, error="EA data folder not found. Start the EA on a chart first."), 404
    (d / "command.txt").write_text(cmd, encoding="ascii")
    return jsonify(ok=True, cmd=cmd)


# ---------------------------------------------------------------- backtests

def run_dirs():
    dirs = []
    d = data_dir()
    for base in [d / "results" if d else None, REPO_RESULTS]:
        if base and base.exists():
            dirs += [p for p in base.iterdir() if (p / "run.json").exists()]
    return sorted(dirs, key=lambda p: p.stat().st_mtime, reverse=True)


def run_summary(p):
    r = read_json(p / "run.json") or {}
    r["_id"] = p.name
    r["_mtime"] = p.stat().st_mtime
    return r


@app.get("/api/backtests")
def api_backtests():
    return jsonify([run_summary(p) for p in run_dirs()])


@app.get("/api/backtests/<run_id>")
def api_backtest(run_id):
    for p in run_dirs():
        if p.name == run_id:
            trades = read_csv(p / "trades.csv")
            return jsonify(run=run_summary(p), trades=trades[::-1], equity=downsample(read_csv(p / "equity.csv")),
                           stats=trade_stats(trades))
    abort(404)


# ---------------------------------------------------------------- overview

@app.get("/api/overview")
def api_overview():
    runs = run_dirs()
    latest = run_summary(runs[0]) if runs else None
    d = live_dir()
    trades = read_csv(d / "trades.csv") if d else []
    return jsonify(live=live_status(), live_stats=trade_stats(trades), latest_backtest=latest,
                   backtest_count=len(runs))


# ---------------------------------------------------------------- static

@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/static/<path:name>")
def static_files(name):
    return send_from_directory(STATIC, name)


if __name__ == "__main__":
    host = os.environ.get("BATMAN_HOST", "127.0.0.1")
    port = int(os.environ.get("BATMAN_PORT", "8050"))
    print(f"BATMAN portal: http://{host}:{port}")
    print(f"MT5 data folder: {data_dir() or 'not found yet (set BATMAN_DATA_DIR)'}")
    app.run(host=host, port=port, debug=False)
