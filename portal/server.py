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
    BATMAN_MT5_DIR    MT5 install folder (with terminal64.exe), for portal-started backtests
    BATMAN_MT5_DATA_DIR  MT5 data folder (with MQL5 and Tester), if it is not the install folder
    BATMAN_WINE       wine binary used to start MT5 on macOS and Linux
    BATMAN_WINEPREFIX wine prefix of the MT5 install on macOS and Linux
    BATMAN_MT5_SERVICE  Linux: systemd service that opens MT5, default batman-mt5
    BATMAN_STORE_DIR  folder for saved strategies and news, default portal/store
"""

import csv
import datetime as dt
import glob
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory, session

from accounts import AccountError, Accounts
from ai import AiDesk, AiError
from flow import Flow
from news import News
from strategies import DEFAULT_PARAMS, FIELDS, StrategyError, StrategyStore, check_timeframes, tester_inputs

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

# Which page files this portal serves. An open page compares it to notice that it is out of date.
PAGE_VERSION = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(STATIC.glob("*.*")))).hexdigest()[:12]


@app.after_request
def page_version(response):
    response.headers["X-Page-Version"] = PAGE_VERSION
    return response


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
    f"{os.environ.get('BATMAN_WINEPREFIX', '~/.mt5')}/{_COMMON}",     # Linux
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

MARKETS = {"gold": "live", "btc": "live-btc"}     # the folder the EA on each chart writes to

MARKET_NAMES = {"gold": "gold", "btc": "BTC"}


def live_dir(market="gold"):
    d = data_dir()
    return d / MARKETS[market] if d else None


def asked_market():
    """?market= of a live request; gold when it is left out."""
    m = request.args.get("market", "gold")
    return m if m in MARKETS else abort(400)


def live_status(market="gold"):
    d = live_dir(market)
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
    return jsonify(live_status(asked_market()))


@app.get("/api/live/equity")
def api_live_equity():
    d = live_dir(asked_market())
    rows = read_csv(d / "equity.csv") if d else []
    return jsonify(downsample(rows))


@app.get("/api/live/trades")
def api_live_trades():
    d = live_dir(asked_market())
    rows = read_csv(d / "trades.csv") if d else []
    return jsonify(trades=rows[-300:][::-1], stats=trade_stats(rows))


@app.post("/api/live/command")
def api_live_command():
    cmd = str((request.get_json(silent=True) or {}).get("cmd", "")).upper()
    if cmd not in {"PAUSE", "RESUME", "CLOSEALL", "RESETSTOP"}:
        abort(400)
    market = asked_market()
    d = live_dir(market)
    if not d or not d.exists():
        return jsonify(ok=False, error=f"No EA on a {MARKET_NAMES[market]} chart yet. Start it in MT5 first."), 404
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


def run_summary(p, tags=None):
    """run.json plus, for runs started from a saved strategy, which strategy it was."""
    r = read_json(p / "run.json") or {}
    r["_id"] = p.name
    r["saved_strategy"] = (STORE.runs() if tags is None else tags).get(r.get("tag"))
    r["_mtime"] = p.stat().st_mtime
    return r


@app.get("/api/backtests")
def api_backtests():
    tags = STORE.runs()
    return jsonify([run_summary(p, tags) for p in run_dirs()])


@app.get("/api/backtests/<run_id>")
def api_backtest(run_id):
    for p in run_dirs():
        if p.name == run_id:
            trades = read_csv(p / "trades.csv")
            return jsonify(run=run_summary(p), trades=trades[::-1], equity=downsample(read_csv(p / "equity.csv")),
                           stats=trade_stats(trades))
    abort(404)


# ---------------------------------------------------------------- tester runner
# Starts MT5 Strategy Tester runs from the portal: writes a tester .ini and
# launches terminal64.exe /config:<ini> (through wine on macOS and Linux). The EA writes
# results/<run_id>/ at the end of each run exactly like a manual tester run.

IS_MAC = sys.platform == "darwin"
USES_WINE = sys.platform != "win32"
MT5_ALWAYS_ON = USES_WINE and not IS_MAC     # Linux server: MT5 runs as a service, so every run closes and reopens it
WINEPREFIX = Path(os.environ.get(
    "BATMAN_WINEPREFIX",
    "~/Library/Application Support/net.metaquotes.wine.metatrader5" if IS_MAC else "~/.mt5")).expanduser()
WINE = Path(os.environ.get("BATMAN_WINE",
    "/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine" if IS_MAC else "/usr/bin/wine"))
MT5_DIR = Path(os.environ.get(
    "BATMAN_MT5_DIR",
    WINEPREFIX / "drive_c/Program Files/MetaTrader 5" if USES_WINE else r"C:\Program Files\MetaTrader 5")).expanduser()
MT5_DATA_DIR = Path(os.environ.get("BATMAN_MT5_DATA_DIR", MT5_DIR)).expanduser()
MT5_APP_NAME = "MetaTrader 5"

TIMEFRAMES = {"M1": "M1", "M5": "M5", "M15": "M15", "M30": "M30", "H1": "H1", "H4": "H4", "D1": "D1"}
MODELS = {"real_ticks": 4, "every_tick": 0, "ohlc_m1": 1, "open_prices": 2}
LEVERAGES = {"1:30", "1:50", "1:100", "1:200", "1:500"}
SYMBOL_RE = re.compile(r"^[A-Za-z0-9._#+\-]{1,32}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
JOB_TIMEOUT = 4 * 3600
MAX_QUEUE = 20
EXIT_GRACE_SEC = 30          # MT5 closes itself after a test; past this, once the result is there, close it
SLOW_LOAD_SEC = 120           # no progress from the EA after this long: say what it may be

# The steps of one run, in order. "close" is only there when MT5 had to be closed first.
STEPS = {"sent": "Request received", "close": "Close MT5", "load": "Open MT5, load prices", "test": "Test the strategy", "save": "Save the result"}

STORE = StrategyStore(os.environ.get("BATMAN_STORE_DIR", ROOT / "store"), TIMEFRAMES, SYMBOL_RE)
NEWS = News(STORE.file.parent)
FLOW = Flow()

JOBS = []
JOBS_LOCK = threading.Lock()
JOBS_WAKE = threading.Event()
# Set when a run closed MT5: waiting (until the queue is empty) -> running -> done or failed
REOPEN = {"state": None}


def _win_path(p):
    """Path inside the wine prefix -> C:\\... path for terminal64.exe."""
    if not USES_WINE:
        return str(p)
    rel = Path(p).relative_to(WINEPREFIX / "drive_c")
    return "C:\\" + "\\".join(rel.parts)


def mt5_installed():
    return (MT5_DIR / "terminal64.exe").exists() and (not USES_WINE or WINE.exists())


def mt5_running():
    try:
        if USES_WINE:
            return subprocess.run(["pgrep", "-f", "terminal64.exe"], capture_output=True).returncode == 0
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq terminal64.exe"], capture_output=True, text=True).stdout
        return "terminal64.exe" in out
    except OSError:
        return False


def mt5_quit(timeout=90):
    if USES_WINE:
        env = dict(os.environ, WINEPREFIX=str(WINEPREFIX), WINEDEBUG="-all")
        try:
            subprocess.run([str(WINE), "taskkill", "/IM", "terminal64.exe"], capture_output=True, env=env, timeout=60)
        except subprocess.TimeoutExpired:
            return False
    else:
        subprocess.run(["taskkill", "/IM", "terminal64.exe"], capture_output=True)
    end = time.time() + timeout
    while time.time() < end:
        if not mt5_running():
            return True
        time.sleep(2)
    return False


def mt5_force_quit():
    """End a test MT5 that does not close when asked, with its tester process."""
    for name in ("terminal64.exe", "metatester64.exe"):
        cmd = ["taskkill", "/F", "/IM", name]
        env = dict(os.environ, WINEPREFIX=str(WINEPREFIX), WINEDEBUG="-all") if USES_WINE else None
        try:
            subprocess.run(([str(WINE)] if USES_WINE else []) + cmd, capture_output=True, env=env, timeout=20)
        except subprocess.TimeoutExpired:
            pass
        if USES_WINE:             # taskkill needs a wineserver that answers; the system's own kill does not
            subprocess.run(["pkill", "-9", "-f", name], capture_output=True)


def mt5_open():
    try:
        if IS_MAC:
            subprocess.Popen(["open", "-a", MT5_APP_NAME])
        elif USES_WINE:
            service = os.environ.get("BATMAN_MT5_SERVICE", "batman-mt5")
            subprocess.run(["sudo", "-n", "systemctl", "restart", service], capture_output=True)
        else:
            subprocess.Popen([str(MT5_DIR / "terminal64.exe")], cwd=str(MT5_DIR))
    except OSError:
        pass


def tester_log_tail(n=6):
    f = MT5_DATA_DIR / "Tester" / "logs" / (dt.date.today().strftime("%Y%m%d") + ".log")
    try:
        lines = f.read_bytes().decode("utf-16", errors="ignore").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines[-n:]:
        parts = ln.split("\t")
        out.append(parts[-1].strip() if parts else ln)
    return out


def _ini_text(job):
    d = lambda s: s.replace("-", ".")
    lines = [
        "[Tester]",
        "Expert=BatmanGold.ex5",
        f"Symbol={job['symbol']}",
        f"Period={job['timeframe']}",
        f"Model={MODELS[job['model']]}",
        "Optimization=0",
        f"FromDate={d(job['from'])}",
        f"ToDate={d(job['to'])}",
        "ForwardMode=0",
        f"Deposit={job['deposit']}",
        "Currency=USD",
        f"Leverage={job['leverage']}",
        "ExecutionMode=0",
        "Visual=0",
        "ShutdownTerminal=1",
        "[TesterInputs]",
        "InpTF=0",                         # PERIOD_CURRENT: signals follow the tester timeframe
        f"InpRunTag={job['id']}",
        *tester_inputs(job["strategy"]["params"] if job["strategy"] else DEFAULT_PARAMS),
    ]
    return "\r\n".join(lines) + "\r\n"


def _find_result(job):
    """The results/<run_id>/ folder this job produced (by tag, else newest since start)."""
    newest = None
    for p in run_dirs():
        r = read_json(p / "run.json") or {}
        if r.get("tag") == job["id"]:
            return p.name
        if newest is None and p.stat().st_mtime >= job["started_at"] - 5:
            newest = p.name
    return newest


def _set(job, **kw):
    with JOBS_LOCK:
        job.update(kw)


def _step(job, key, note=""):
    now = time.time()
    _set(job, step=key, step_at=now, note=note, step_starts=dict(job["step_starts"], **{key: now}))


def _progress_file(job):
    d = data_dir()
    return d / "progress" / f"{job['id']}.json" if d else None


def _read_progress(job):
    """Take over what the EA last wrote about this run: simulated time, closed trades, balance."""
    f = _progress_file(job)
    p = read_json(f) if f and f.exists() else None
    try:
        at = dt.datetime.fromisoformat(p["time"])
        start, end = (dt.datetime.fromisoformat(job[k]) for k in ("from", "to"))
        new = dict(percent=round(min(100, max(0, (at - start) / (end - start) * 100)), 1),
                   sim_date=at.date().isoformat(), trades=int(p["trades"]), balance=float(p["balance"]))
    except (TypeError, KeyError, ValueError):          # nothing yet, or half written
        if job["step"] == "load" and time.time() - job["step_at"] > SLOW_LOAD_SEC:
            _set(job, note="No progress from the EA yet. MT5 may still be downloading prices, "
                           "or the EA in MT5 is an older version: compile it again to see the %.")
        return
    if job["step"] == "load":
        _step(job, "test")
    _set(job, progress=new)


def _result_written(job):
    """True once the EA has written this run's run.json, which it does last."""
    return any(p.stat().st_mtime >= job["started_at"] - 5 and (read_json(p / "run.json") or {}).get("tag") == job["id"]
               for p in run_dirs())


def _close_test_mt5():
    if mt5_running() and not mt5_quit(timeout=20):
        mt5_force_quit()


class Stopped(Exception):
    """The user closed the running job on the page."""


def _wait_while(alive, job, deadline):
    """Follow the run while MT5 is up. False = the time limit was reached.

    An open menu or dialog can keep MT5 from closing itself after the test. The result is
    complete by then, so MT5 is closed here instead of holding up the queue."""
    while alive():
        if job["stop"]:
            raise Stopped
        if time.time() > deadline:
            return False
        if job["step"] == "save":
            if time.time() - job["step_at"] > EXIT_GRACE_SEC:
                _close_test_mt5()
        elif _result_written(job):
            _step(job, "save")
        else:
            _read_progress(job)
        time.sleep(1)
    return True


def _stop_job(job):
    """Close the MT5 of a stopped test and drop the half result the EA may have written."""
    _close_test_mt5()
    time.sleep(2)
    for p in run_dirs():
        if (read_json(p / "run.json") or {}).get("tag") == job["id"]:
            shutil.rmtree(p, ignore_errors=True)
    _set(job, status="cancelled", note="")


def _run_job(job):
    if not mt5_installed():
        return _set(job, status="failed", error=f"MT5 not found in {MT5_DIR}")
    if mt5_running():
        if not job["close_mt5"]:
            return _set(job, status="failed",
                        error="MT5 is open. Close MT5 (or tick 'Close MT5 during the run') and press Run again. "
                              "You can also run it from MT5's Strategy Tester: results show here automatically.")
        _set(job, status="running", steps=["sent", "close"] + job["steps"][1:], started_at=time.time())
        _step(job, "close")
        if not mt5_quit():
            return _set(job, status="failed", error="Could not close MT5. Close it yourself and run again.")
        REOPEN["state"] = "waiting"
        if job["stop"]:
            return _set(job, status="cancelled", note="")

    ini = MT5_DIR / f"batman_portal_{job['id']}.ini"
    ini.write_text(_ini_text(job), encoding="ascii")
    env = dict(os.environ, WINEPREFIX=str(WINEPREFIX), WINEDEBUG="-all")
    cmd = ([str(WINE)] if USES_WINE else []) + [
        str(MT5_DIR / "terminal64.exe") if not USES_WINE else "terminal64.exe", "/config:" + _win_path(ini)]
    _set(job, status="running", started_at=job["started_at"] or time.time())
    _step(job, "load")
    try:
        proc = subprocess.Popen(cmd, cwd=str(MT5_DIR), env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + JOB_TIMEOUT
        if not _wait_while(lambda: proc.poll() is None, job, deadline):
            proc.kill()
            return _set(job, status="failed", error=f"Timed out after {JOB_TIMEOUT // 3600} h")
        # MT5 may install an update and restart itself with the same /config: wait for that copy too
        time.sleep(5)
        if not _wait_while(mt5_running, job, deadline):
            mt5_quit()
            return _set(job, status="failed", error=f"Timed out after {JOB_TIMEOUT // 3600} h")
    except Stopped:
        return _stop_job(job)
    except OSError as e:
        return _set(job, status="failed", error=f"Could not start MT5: {e}")
    finally:
        for f in (ini, _progress_file(job)):
            try:
                f and f.unlink()
            except OSError:
                pass

    if job["step"] != "save":
        _step(job, "save")
    time.sleep(2)
    _dir_cache["t"] = 0
    run_id = _find_result(job)
    if run_id:
        _set(job, status="done", run_id=run_id, note="")
    else:
        _set(job, status="failed",
             error="MT5 closed but the EA wrote no results. Last tester lines: " + " | ".join(tester_log_tail(3)))


def _reopen_mt5(timeout=60):
    REOPEN["state"] = "running"
    ok = False
    try:
        mt5_open()
        end = time.time() + timeout
        while not (ok := mt5_running()) and time.time() < end:
            time.sleep(1)
    finally:
        REOPEN["state"] = "done" if ok else "failed"


def _worker():
    while True:
        job = None
        with JOBS_LOCK:
            job = next((j for j in JOBS if j["status"] == "queued"), None)
        if not job:
            JOBS_WAKE.wait(5)
            JOBS_WAKE.clear()
            continue
        try:
            _run_job(job)
        except Exception as e:                       # keep the worker alive
            _set(job, status="failed", error=str(e))
        finally:
            _set(job, finished_at=time.time())
        with JOBS_LOCK:
            more = any(j["status"] == "queued" for j in JOBS)
        if not more and REOPEN["state"] == "waiting":
            _reopen_mt5()


threading.Thread(target=_worker, daemon=True, name="tester-worker").start()


def _step_seconds(job, key):
    """How long a step took, or has been running. None if it did not start."""
    start = job["step_starts"].get(key)
    if start is None:
        return None
    later = [t for t in job["step_starts"].values() if t > start]
    return round(min(later, default=job["finished_at"] or time.time()) - start)


STEPS_STATE = {"running": "running", "failed": "failed"}       # state of the step a job is at


def _public(job):
    """A job as the page shows it, with every step marked waiting, running, done or failed."""
    j = {k: v for k, v in job.items() if k not in ("step_at", "step_starts")}
    now, at = STEPS_STATE.get(job["status"], "waiting"), job["step"]
    reached = job["steps"].index(at) if at in job["steps"] else 0
    j["steps"] = [dict(label=STEPS[k], seconds=_step_seconds(job, k),
                       state="done" if k == "sent" or job["status"] == "done" or (at and i < reached)
                       else now if at and i == reached else "waiting") for i, k in enumerate(job["steps"])]
    pct = (job["progress"] or {}).get("percent", 0)
    if job["status"] == "running" and at == "test" and pct >= 5:   # earlier than that is only a guess
        j["left"] = int((time.time() - job["step_at"]) * (100 - pct) / pct)
    if job["status"] == "running" and job.get("started_at"):
        j["elapsed"] = int(time.time() - job["started_at"])
    elif job.get("started_at") and job.get("finished_at"):
        j["elapsed"] = int(job["finished_at"] - job["started_at"])
    return j


# ---------------------------------------------------------------- MT5 accounts

class Mt5Control:
    """What the account switch needs from MT5."""
    running, quit, force_quit, open = map(staticmethod, (mt5_running, mt5_quit, mt5_force_quit, mt5_open))

    @staticmethod
    def config_dir():
        """Folder of MT5's common.ini: beside the program or in the user's AppData. The newest one is in use."""
        found = [*MT5_DATA_DIR.glob("[Cc]onfig/common.ini"),
                 *WINEPREFIX.glob("drive_c/users/*/AppData/Roaming/MetaQuotes/Terminal/*/[Cc]onfig/common.ini")]
        return max(found, key=lambda p: p.stat().st_mtime).parent if found else None

    @staticmethod
    def login_file():
        return MT5_DIR / f"{LOGIN_FILE}{secrets.token_hex(4)}.ini"

    @staticmethod
    def start(ini):
        subprocess.Popen([str(WINE), "terminal64.exe", "/config:" + _win_path(ini)], cwd=str(MT5_DIR),
                         env=dict(os.environ, WINEPREFIX=str(WINEPREFIX), WINEDEBUG="-all"),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


LOGIN_FILE = "batman_login_"
ACCOUNTS = Accounts(STORE.file.parent, Mt5Control, live_status,
                    lambda: [d for d in map(live_dir, MARKETS) if d and d.is_dir()])


def drop_login_files():
    """A portal that was killed during a sign-in may have left the file with the password."""
    for f in [*MT5_DIR.glob(LOGIN_FILE + "*")]:
        f.unlink(missing_ok=True)


@app.errorhandler(AccountError)
def account_error(e):
    return jsonify(ok=False, error=str(e)), 400


@app.get("/api/accounts")
def api_accounts():
    return jsonify(**ACCOUNTS.state(), available=MT5_ALWAYS_ON and mt5_installed())


@app.post("/api/accounts/use")
def api_account_use():
    """Switch to a saved account, or sign in to a new one when a password is sent."""
    if not request.is_json:
        abort(415)
    if not (MT5_ALWAYS_ON and mt5_installed()):
        raise AccountError("Accounts can be changed only on the server.")
    with JOBS_LOCK:                                                # no backtest may start in between
        if _tester_busy():
            raise AccountError("A backtest is running. Try again when it is finished.")
        work = ACCOUNTS.begin(request.get_json(silent=True))
    threading.Thread(target=work, daemon=True, name="account-switch").start()
    return jsonify(ok=True)


@app.delete("/api/accounts/<login>")
def api_account_remove(login):
    ACCOUNTS.remove(login)
    return jsonify(ok=True)


def _tester_busy():
    """Also true for a finished run whose MT5 still has to be reopened. Call with JOBS_LOCK held."""
    return any(j["status"] in ("queued", "running") for j in JOBS) or REOPEN["state"] in ("waiting", "running")


@app.get("/healthz")
def healthz():
    """For the server's update script, so it needs no login: is the portal up, and may it be
    restarted now? Not during a backtest or a change of account."""
    with JOBS_LOCK:
        busy = _tester_busy() or ACCOUNTS.busy()
    return jsonify(ok=True, busy=busy)


@app.get("/api/tester/config")
def api_tester_config():
    today = dt.date.today()
    return jsonify(mt5_found=mt5_installed(), mt5_running=mt5_running(), mt5_always_on=MT5_ALWAYS_ON, mt5_dir=str(MT5_DIR),
                   timeframes=list(TIMEFRAMES), models=list(MODELS), leverages=sorted(LEVERAGES, key=lambda x: int(x[2:])),
                   defaults=dict(symbol="XAUUSD", timeframes=["M15"], model="real_ticks", deposit=10000,
                                 leverage="1:100", **{"from": (today - dt.timedelta(days=365)).isoformat(),
                                                      "to": today.isoformat()}))


@app.get("/api/tester/jobs")
def api_tester_jobs():
    """The running job, then the queue in the order it will run, then the latest finished ones."""
    with JOBS_LOCK:
        active = [j for s in ("running", "queued") for j in JOBS if j["status"] == s]
        ended = sorted((j for j in JOBS if j["status"] not in ("queued", "running")),
                       key=lambda j: j["finished_at"] or 0, reverse=True)[:10]
        jobs = [_public(j) for j in active + ended]
    return jsonify(jobs=jobs, reopen=REOPEN["state"], mt5_running=mt5_running())


@app.post("/api/tester/run")
def api_tester_run():
    if not request.is_json:
        abort(415)
    b = request.get_json(silent=True) or {}
    err = lambda m: (jsonify(ok=False, error=m), 400)
    symbol = str(b.get("symbol", "")).strip()
    if not SYMBOL_RE.match(symbol):
        return err("Invalid symbol")
    tfs = b.get("timeframes")
    if not isinstance(tfs, list) or not tfs or any(t not in TIMEFRAMES for t in tfs):
        return err("Pick one or more timeframes")
    tfs = [t for t in TIMEFRAMES if t in tfs]                      # dedupe, fixed order
    model = b.get("model")
    if model not in MODELS:
        return err("Invalid model")
    lev = b.get("leverage", "1:100")
    if lev not in LEVERAGES:
        return err("Invalid leverage")
    f, t = str(b.get("from", "")), str(b.get("to", ""))
    try:
        if not (DATE_RE.match(f) and DATE_RE.match(t)):
            raise ValueError
        df, dtt = dt.date.fromisoformat(f), dt.date.fromisoformat(t)
    except ValueError:
        return err("Dates must be YYYY-MM-DD")
    if df >= dtt or dtt > dt.date.today() + dt.timedelta(days=1) or (dtt - df).days > 3660:
        return err("Date range must be From < To, up to today, at most 10 years")
    try:
        deposit = int(b.get("deposit", 10000))
    except (TypeError, ValueError):
        return err("Deposit must be a number")
    if not 100 <= deposit <= 10_000_000:
        return err("Deposit must be 100 to 10,000,000")
    strategy = None                                                # none = the EA's default settings
    if b.get("strategy_id"):
        strategy = STORE.get(b["strategy_id"])
        if not strategy:
            return err("This strategy no longer exists")
        check_timeframes(strategy["params"], tfs)
        strategy = STORE.snapshot(strategy)                        # a later edit must not change a queued run
    close_mt5 = MT5_ALWAYS_ON or b.get("close_mt5") is True
    with JOBS_LOCK:
        if ACCOUNTS.busy():
            return err("MT5 is changing its account. Try again in a minute.")
        if sum(j["status"] in ("queued", "running") for j in JOBS) + len(tfs) > MAX_QUEUE:
            return err("Too many runs queued")
        new = []
        for tf in tfs:
            job = dict(id=secrets.token_hex(4), symbol=symbol, timeframe=tf, model=model, leverage=lev,
                       deposit=deposit, close_mt5=close_mt5, strategy=strategy, status="queued", created_at=time.time(),
                       started_at=None, finished_at=None, run_id=None, error=None, note="",
                       steps=["sent", "load", "test", "save"], step=None, step_at=None, step_starts={}, progress=None, stop=False,
                       **{"from": f, "to": t})
            new.append(job)
        if strategy:                                               # saved before the worker can pick a job up
            STORE.record_runs([j["id"] for j in new], strategy)
        JOBS.extend(new)
        new = [_public(j) for j in new]
    JOBS_WAKE.set()
    return jsonify(ok=True, jobs=new)


@app.post("/api/tester/jobs/<job_id>/close")
def api_tester_close(job_id):
    """The x of a row: a waiting or finished job leaves the list, a running test is stopped.
    Results of finished tests stay under Runs."""
    with JOBS_LOCK:
        job = next((j for j in JOBS if j["id"] == job_id), None)
        if not job:
            return jsonify(ok=True)                                # already gone
        if job["status"] != "running":
            JOBS.remove(job)
        elif job["step"] == "save":
            return jsonify(ok=False, error="The test is already finished and is being saved"), 409
        else:
            job.update(stop=True, note="Stopping…")
    return jsonify(ok=True)


# ---------------------------------------------------------------- strategies

@app.errorhandler(StrategyError)
def strategy_error(e):
    return jsonify(ok=False, error=str(e)), 400


@app.get("/api/strategies")
def api_strategies():
    """All strategies, each with its number of backtests and the newest result."""
    tags, by_strategy = STORE.runs(), {}
    for p in run_dirs():                                           # newest first
        r = run_summary(p, tags)
        if r["saved_strategy"]:
            by_strategy.setdefault(r["saved_strategy"]["id"], []).append(r)
    out = []
    for s in STORE.list():
        runs = by_strategy.get(s["id"], [])
        out.append(dict(s, run_count=len(runs), last_run=runs[0] if runs else None))
    return jsonify(strategies=out, fields=FIELDS, timeframes=list(TIMEFRAMES))


@app.post("/api/strategies")
def api_strategy_create():
    return jsonify(ok=True, strategy=STORE.create(request.get_json(silent=True)))


@app.put("/api/strategies/<sid>")
def api_strategy_update(sid):
    s = STORE.update(sid, request.get_json(silent=True))
    return jsonify(ok=True, strategy=s) if s else (jsonify(ok=False, error="This strategy no longer exists"), 404)


@app.delete("/api/strategies/<sid>")
def api_strategy_delete(sid):
    if STORE.delete(sid):
        return jsonify(ok=True)
    return jsonify(ok=False, error="This strategy no longer exists"), 404


# ---------------------------------------------------------------- AI research

def ai_news():
    """The news feed cut down for the AI: headlines of the last 2 days, events from 6 hours ago to 2 days ahead."""
    n, now = NEWS.public(), time.time()
    utc = lambda t: time.strftime("%Y-%m-%d %H:%M", time.gmtime(t))
    items = [dict(time_utc=utc(h["at"]), title=h["title"], source=h["source"]) for h in n["headlines"] if h["at"] > now - 2 * 86400][:40]
    events = [dict(time_utc=utc(e["at"]), title=e["title"], impact=e["impact"], forecast=e["forecast"], previous=e["previous"])
              for e in n["events"] if now - 6 * 3600 < e["at"] < now + 2 * 86400]
    return dict(items=items, events=events, late=[s["name"] for s in n["sources"] if s["late"]])


AI = AiDesk(STORE.file.parent, live_status, live_dir, ai_news)      # its thread starts with the server, not on import


@app.errorhandler(AiError)
def ai_error(e):
    return jsonify(ok=False, error=str(e)), 400


@app.get("/api/ai")
def api_ai():
    return jsonify(AI.state())


@app.put("/api/ai/jobs/<name>")
def api_ai_job(name):
    AI.set_job(name, request.get_json(silent=True))
    return jsonify(ok=True)


@app.delete("/api/ai/jobs/<name>")
def api_ai_job_delete(name):
    AI.delete_job(name)
    return jsonify(ok=True)


@app.put("/api/ai/settings")
def api_ai_settings():
    b = request.get_json(silent=True) or {}
    if "every_hours" in b:
        AI.set_schedule(b["every_hours"])
    if "auto" in b:
        AI.set_auto(b["auto"])
    return jsonify(ok=True)


@app.post("/api/ai/research")
def api_ai_research():
    AI.ask_research()
    return jsonify(ok=True)


# ---------------------------------------------------------------- overview

@app.get("/api/overview")
def api_overview():
    runs = run_dirs()
    latest = run_summary(runs[0]) if runs else None
    d = live_dir()
    trades = read_csv(d / "trades.csv") if d else []
    return jsonify(live=live_status(), live_stats=trade_stats(trades), latest_backtest=latest,
                   backtest_count=len(runs))


# ---------------------------------------------------------------- news

@app.get("/api/news")
def api_news():
    return jsonify(NEWS.public())


@app.post("/api/news/refresh")
def api_news_refresh():
    """The "Refresh now" button. `result` says per source: ok, failed, or fresh (read a moment ago)."""
    result = NEWS.update(force=True)
    return jsonify(result=result, news=NEWS.public())


# ---------------------------------------------------------------- order flow

@app.get("/api/flow")
def api_flow():
    """Gold bought and sold per minute. Only for the page: nothing here trades."""
    return jsonify(FLOW.public())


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
    drop_login_files()
    NEWS.start()                # not at import: the update script imports this file to check it
    AI.start()
    app.run(host=host, port=port, debug=False)
