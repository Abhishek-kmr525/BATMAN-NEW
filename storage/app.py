"""
Media storage - a small, private web page to upload, preview and download files.

It is separate from the trading portal: own program, own Linux user, own password, own folder.
The files are in the owner's Google Drive once that is connected (drive.py), before that on the server's disk (local.py).

Environment variables:
    STORE_DIR            folder for the files, small pictures and the Google connection (needed)
    STORE_PASSWORD_FILE  file with the password (needed)
    STORE_COOKIE_PATH    path of the page on the public address, default /
    STORE_TITLE          name shown on the page, default "Media storage"
    STORE_RESERVE_GB     disk space that uploads never touch, default 8
    STORE_INSECURE=1     allow the login over plain http (tests only)
"""

import hashlib
import hmac
import html
import os
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory, session
from werkzeug.exceptions import HTTPException

from common import ROOT, body, fail

if (ROOT / "drive.json").exists():
    import drive as store
else:
    import local as store

STATIC = Path(__file__).resolve().parent / "static"
TITLE = os.environ.get("STORE_TITLE", "Media storage")
PASSWORD = Path(os.environ["STORE_PASSWORD_FILE"]).read_text().strip()
if len(PASSWORD) < 12:
    raise SystemExit("The password is too short")

app = Flask(__name__, static_folder=None)
app.secret_key = hashlib.sha256(b"session:" + PASSWORD.encode()).digest()      # a new password signs everyone out
app.config.update(SESSION_COOKIE_NAME="store", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                  SESSION_COOKIE_SECURE=os.environ.get("STORE_INSECURE") != "1",
                  SESSION_COOKIE_PATH=os.environ.get("STORE_COOKIE_PATH", "/"), PERMANENT_SESSION_LIFETIME=30 * 86400)
app.register_blueprint(store.bp)


# ---------------------------------------------------------------- access

@app.before_request
def guard():
    p = request.path
    if request.method not in ("GET", "HEAD") and request.headers.get("X-Store") != "1":
        abort(403)            # another website cannot send this header
    if p in ("/", "/healthz", "/api/login", "/api/state") or p.startswith("/static/"):
        return
    if session.get("ok") is not True:
        abort(401)


@app.after_request
def headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Robots-Tag"] = "noindex"
    if "Content-Security-Policy" not in r.headers:
        r.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' blob: data:; media-src 'self' blob:; font-src 'self' blob: data:; connect-src 'self'" + store.CONNECT + "; "
            "worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    r.headers.setdefault("Cache-Control", "no-store")
    return r


@app.errorhandler(HTTPException)
def http_error(e):
    return jsonify(error=e.description), e.code


@app.post("/api/login")
def login():
    given = str(body().get("password", "")).strip()
    if not hmac.compare_digest(given.encode(), PASSWORD.encode()):
        fail(403, "Wrong password")
    session.permanent = True
    session["ok"] = True
    return jsonify(ok=True)


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/state")
def state():
    return jsonify(ok=session.get("ok") is True)


@app.get("/healthz")
def healthz():
    return jsonify(ok=True)


# ---------------------------------------------------------------- page

@app.get("/")
def index():
    return (STATIC / "index.html").read_text().replace("{{title}}", html.escape(TITLE))


@app.get("/static/<path:name>")
def static_files(name):
    r = send_from_directory(STATIC, name)
    r.headers["Cache-Control"] = "no-cache"
    return r
