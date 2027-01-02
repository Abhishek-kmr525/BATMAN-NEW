"""
Keeps the files in the owner's Google Drive, in one folder that this program made.

The permission it asks for (drive.file) covers only files it created itself: it can't see anything else in the Drive.
The browser sends the files straight to Google, with an upload address that is good for that one file only. So
neither the Google login nor the upload traffic passes through the page's users or this server.

    python drive.py connect < client.json     connect a Google account (once), then move the files from the disk there

STORE_DIR/drive.json holds the connection, STORE_DIR/thumbs the small pictures.
"""

import datetime as dt
import hashlib
import json
import os
import re
import sys
import threading
import time
from urllib.parse import quote

import requests
from flask import Blueprint, Response, abort, jsonify, request

from common import (FILE_CSP, FILES, INLINE, KEEP_UNFINISHED, ROOT, THUMBS, UPLOADS, body, fail, parts, thumb_data,
                    upload_wish)

CONF = ROOT / "drive.json"
GOOGLE = os.environ.get("STORE_TEST_GOOGLE")                       # tests only: a stand-in for Google
API = GOOGLE or "https://www.googleapis.com"
OAUTH = GOOGLE or "https://oauth2.googleapis.com"
CONNECT = " " + API                                                # the browser may send uploads there
SCOPE = "https://www.googleapis.com/auth/drive.file"
FOLDER = "application/vnd.google-apps.folder"
FIELDS = "id,name,mimeType,size,modifiedTime,hasThumbnail"
KEEP_LIST = 300                                                    # seconds a folder's names are remembered

bp = Blueprint("store", __name__)
NET = requests.Session()
NET.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=40))
LOCK = threading.RLock()      # one thread at a time looks up or makes folders and chooses names
TOKEN = {"value": "", "until": 0.0}
IDS = {}                      # folder path -> Drive id
NAMES = {}                    # folder id -> {"until": time, "files": {name: (size, date, id)}}
ABOUT = {}                    # file id -> (name, size)
FREE = {"value": 0, "until": 0.0}


class Gone(Exception):
    """Google does not know this file or upload any more."""


# ---------------------------------------------------------------- talking to Google

def conf():
    return json.loads(CONF.read_text())


def token():
    with LOCK:
        if time.time() > TOKEN["until"]:
            c = conf()
            r = NET.post(OAUTH + "/token", timeout=20, data={
                "client_id": c["client_id"], "client_secret": c["client_secret"],
                "refresh_token": c["refresh_token"], "grant_type": "refresh_token"})
            if r.status_code in (400, 401):
                fail(403, "The connection to Google Drive has ended. It has to be connected again.")
            r.raise_for_status()
            d = r.json()
            TOKEN.update(value=d["access_token"], until=time.time() + d["expires_in"] - 120)
        return TOKEN["value"]


def google(method, url, headers=None, ok=(200, 204), **kw):
    """One request, tried again when Google is busy. Other trouble ends the page's request with a clear answer."""
    kw.setdefault("timeout", 30)
    for n in range(4):
        if n:
            time.sleep(2 ** n / 2)
        try:
            r = NET.request(method, url if url.startswith("http") else API + url,
                            headers={"Authorization": "Bearer " + token(), **(headers or {})}, **kw)
        except requests.RequestException:
            continue
        if r.status_code in ok:
            return r
        if r.status_code in (404, 410):
            raise Gone
        why = r.text if r.status_code in (400, 403) else ""
        r.close()
        if "storageQuotaExceeded" in why:
            fail(507, "The Google Drive is full", free=0)
        if "ploadLimitExceeded" in why or "dailyLimitExceeded" in why:
            fail(507, "Google's upload limit for today is reached. Try again tomorrow.")
        if r.status_code == 401:
            TOKEN["until"] = 0
        elif r.status_code == 400 or r.status_code == 403 and "ateLimitExceeded" not in why:
            fail(403, "Google Drive refused this")
    fail(503, "Google Drive does not answer")


@bp.app_errorhandler(Gone)
def gone(_):
    return jsonify(error="This is not there any more"), 404


@bp.app_errorhandler(requests.RequestException)
def no_answer(_):
    return jsonify(error="Google Drive does not answer"), 503


def find(q, fields=FIELDS):
    page = None
    while True:
        d = google("GET", "/drive/v3/files", params={"q": q, "pageSize": 1000, "pageToken": page, "spaces": "drive",
                                                     "fields": f"nextPageToken,files({fields})"}).json()
        yield from d["files"]
        page = d.get("nextPageToken")
        if not page:
            return


def when(f):
    return int(dt.datetime.fromisoformat(f["modifiedTime"].replace("Z", "+00:00")).timestamp())


def free():
    if time.time() > FREE["until"]:
        q = google("GET", "/drive/v3/about", params={"fields": "storageQuota"}).json()["storageQuota"]
        FREE.update(value=max(0, int(q["limit"]) - int(q["usage"])) if "limit" in q else 10 ** 15, until=time.time() + 60)
    return FREE["value"]


def forget():
    with LOCK:
        IDS.clear()
        NAMES.clear()
    FREE["until"] = 0


# ---------------------------------------------------------------- folders

def folder_id(path, make=False):
    """Drive id of a folder given as a list of names. Gone when it does not exist and may not be made."""
    with LOCK:
        here = conf()["root"]
        for n in range(1, len(path) + 1):
            key = tuple(path[:n])
            if key not in IDS:
                name = path[n - 1].replace("\\", "\\\\").replace("'", "\\'")
                got = next(find(f"'{here}' in parents and name = '{name}' and mimeType = '{FOLDER}' and trashed = false", "id"), None)
                if not got:
                    if not make:
                        raise Gone
                    got = google("POST", "/drive/v3/files", json={"name": path[n - 1], "mimeType": FOLDER, "parents": [here]}).json()
                IDS[key] = got["id"]
            here = IDS[key]
        return here


def content(fid):
    """Everything in a folder, fresh from Google. Remembers the names, for uploads."""
    items = list(find(f"'{fid}' in parents and trashed = false"))
    with LOCK:
        NAMES[fid] = {"until": time.time() + KEEP_LIST, "files": {}}
        for f in items:
            NAMES[fid]["files"][f["name"]] = (int(f.get("size", -1)), when(f), f["id"])
            ABOUT[f["id"]] = (f["name"], int(f.get("size", 0)))
    return items


def names(fid):
    with LOCK:
        if fid not in NAMES or time.time() > NAMES[fid]["until"]:
            content(fid)
        return NAMES[fid]["files"]


@bp.get("/api/list")
def listing():
    path = parts(request.args.get("path", ""))
    try:
        items = content(folder_id(path))
    except Gone:
        with LOCK:
            IDS.clear()
        fail(404, "This folder is not there any more" if path else "The folder in Google Drive is gone")
    folders = [{"ref": f["id"], "name": f["name"], "at": when(f)} for f in items if f["mimeType"] == FOLDER]
    files = [{"ref": f["id"], "name": f["name"], "size": int(f.get("size", 0)), "at": when(f),
              "thumb": f.get("hasThumbnail", False) or thumb_file(f["id"]).exists()} for f in items if f["mimeType"] != FOLDER]
    return jsonify(folders=folders, files=files, free=free())


@bp.post("/api/mkdir")
def mkdir():
    path = parts(body().get("path"))
    if not path:
        fail(400, "Give the folder a name")
    with LOCK:
        if path[-1] in names(folder_id(path[:-1], make=True)):
            fail(409, "That name is already used here")
        folder_id(path, make=True)
        NAMES.clear()
    return jsonify(ok=True)


# ---------------------------------------------------------------- upload

def session_file(path, size, at):
    return UPLOADS / (hashlib.sha256(json.dumps(["drive", path, size, at]).encode()).hexdigest()[:32] + ".json")


def progress(url, size):
    """How much of an upload Google has: (bytes, None), or (size, the finished file). Gone when it has expired."""
    r = google("PUT", url, headers={"Content-Range": f"bytes */{size}"}, ok=(200, 201, 308), allow_redirects=False)
    if r.status_code != 308:
        return size, r.json()
    got = r.headers.get("Range")                    # "bytes=0-1234"
    return (int(got.rsplit("-", 1)[1]) + 1 if got else 0), None


def begin(path, size, at, origin=None):
    """Start an upload, continue it, or notice that it is complete. The browser also calls this after the last piece."""
    info = session_file(path, size, at)
    try:
        s = json.loads(info.read_text())
        have, done = progress(s["url"], size)
        if done:
            info.unlink(missing_ok=True)
            with LOCK:
                if s["folder"] in NAMES:
                    NAMES[s["folder"]]["files"][s["name"]] = (size, at, done["id"])
                ABOUT[done["id"]] = (s["name"], size)
            return {"done": True, "ref": done["id"]}
        os.utime(info)
        return {"id": info.stem, "url": s["url"], "offset": have}
    except (FileNotFoundError, Gone):
        info.unlink(missing_ok=True)

    with LOCK:
        folder = folder_id(path[:-1], make=True)
        try:
            used = names(folder)
        except Gone:                                # somebody deleted it in Drive itself
            forget()
            folder = folder_id(path[:-1], make=True)
            used = names(folder)
        name = path[-1]
        if name in used and used[name][:2] == (size, at) and used[name][2]:
            return {"done": True, "already": True, "ref": used[name][2]}
        stem, dot, ext = name.rpartition(".")
        n = 2
        while name in used:
            name = f"{stem} ({n}).{ext}" if stem else f"{path[-1]} ({n})"
            n += 1
        used[name] = (size, at, None)               # taken, so that a second upload right now chooses another name
    if size > free():
        used.pop(name, None)
        fail(507, "Not enough space in Google Drive", free=free())
    about = {"name": name, "parents": [folder],
             "modifiedTime": dt.datetime.fromtimestamp(at, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")}
    try:
        if size == 0:
            return {"done": True, "ref": google("POST", "/drive/v3/files", json=about).json()["id"]}
        head = {"X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "application/octet-stream"}
        if origin:
            head["Origin"] = origin                 # lets the browser of this page use the upload address
        ext = path[-1].rpartition(".")[2].lower()
        if ext in INLINE:
            head["X-Upload-Content-Type"] = INLINE[ext]
        r = google("POST", "/upload/drive/v3/files?uploadType=resumable&fields=id", headers=head, json=about)
    except BaseException:
        used.pop(name, None)
        raise
    url = r.headers["Location"]
    info.write_text(json.dumps({"url": url, "folder": folder, "name": name}))
    return {"id": info.stem, "url": url, "offset": 0}


@bp.post("/api/upload")
def upload_start():
    for old in UPLOADS.glob("*.json"):
        try:
            if time.time() - old.stat().st_mtime > KEEP_UNFINISHED:
                old.unlink()
        except FileNotFoundError:
            pass
    return jsonify(begin(*upload_wish(), origin=request.headers.get("Origin")))


# ---------------------------------------------------------------- show and download

def check(ref):
    if not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,120}", ref):
        fail(404, "Not found")
    return ref


def thumb_file(ref):
    return THUMBS / f"{ref}.jpg"


def google_picture(ref, pixels):
    """Google's own picture of a file. It also exists for photos that not every browser can show, such as HEIC."""
    link = google("GET", f"/drive/v3/files/{ref}", params={"fields": "thumbnailLink"}).json().get("thumbnailLink")
    if not link:
        abort(404)
    return google("GET", re.sub(r"=s\d+$", "", link) + f"=s{pixels}").content


def picture(data):
    r = Response(data, mimetype="image/jpeg")
    r.headers["Content-Security-Policy"] = FILE_CSP
    r.headers["Cache-Control"] = "private, max-age=31536000"
    return r


@bp.put("/api/thumb")
def thumb_put():
    ref = check(request.args.get("ref"))
    if ref not in ABOUT:
        fail(404, "Not found")
    thumb_file(ref).write_bytes(thumb_data())
    return jsonify(ok=True)


@bp.get("/thumb/<ref>")
def thumb_get(ref):
    t = thumb_file(check(ref))
    if not t.exists():
        t.write_bytes(google_picture(ref, 500))
    return picture(t.read_bytes())


@bp.get("/big/<ref>")
def big_get(ref):
    return picture(google_picture(check(ref), 2000))


@bp.get("/file/<ref>")
def file_get(ref):
    if check(ref) not in ABOUT:
        f = google("GET", f"/drive/v3/files/{ref}", params={"fields": "name,size"}).json()
        ABOUT[ref] = (f["name"], int(f.get("size", 0)))
    name, size = ABOUT[ref]
    kind = INLINE.get(name.rpartition(".")[2].lower())
    want = request.headers.get("Range", "")
    if not re.fullmatch(r"bytes=(\d+-\d*|-\d+)", want):
        want = ""
    if size:
        r = google("GET", f"/drive/v3/files/{ref}?alt=media", headers={"Range": want} if want else {}, ok=(200, 206, 416), stream=True)
        out = Response(r.iter_content(256 * 1024), status=r.status_code, direct_passthrough=True)
        out.call_on_close(r.close)
        for h in ("Content-Length", "Content-Range"):
            if h in r.headers:
                out.headers[h] = r.headers[h]
    else:
        out = Response(b"")
    out.headers["Accept-Ranges"] = "bytes"
    out.headers["Content-Type"] = kind or "application/octet-stream"
    if not kind or "dl" in request.args:
        out.headers["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(name, safe="")
    out.headers["Content-Security-Policy"] = FILE_CSP
    out.headers["Cache-Control"] = "private, max-age=86400"       # AWS charges for traffic: don't send a photo twice
    return out


# ---------------------------------------------------------------- trash: Drive's own

def refs(key):
    got = body().get(key)
    if not isinstance(got, list) or not got:
        fail(400, "Nothing chosen")
    root = conf()["root"]
    return [check(r) for r in got if r != root]


@bp.post("/api/delete")
def delete():
    for ref in refs("refs"):
        google("PATCH", f"/drive/v3/files/{ref}", json={"trashed": True})
    forget()
    return jsonify(ok=True)


@bp.get("/api/trash")
def trash():
    items = [{"id": f["id"], "path": f["name"], "folder": f["mimeType"] == FOLDER, "size": int(f.get("size", 0))}
             for f in find("trashed = true", FIELDS + ",explicitlyTrashed") if f.get("explicitlyTrashed")]
    return jsonify(items=items, free=free(), note="Google Drive deletes them forever after 30 days.")


@bp.post("/api/restore")
def restore():
    google("PATCH", f"/drive/v3/files/{check(body().get('id'))}", json={"trashed": False})
    forget()
    return jsonify(ok=True)


@bp.post("/api/empty-trash")
def empty_trash():
    """Delete forever, but only what really is in the trash."""
    for ref in refs("ids"):
        try:
            if google("GET", f"/drive/v3/files/{ref}", params={"fields": "trashed"}).json().get("trashed"):
                google("DELETE", f"/drive/v3/files/{ref}")
                thumb_file(ref).unlink(missing_ok=True)
        except Gone:
            pass
    forget()
    return jsonify(ok=True, free=free())


# ---------------------------------------------------------------- connect, on the command line

def connect(client):
    c = client.get("installed") or client.get("web") or client
    r = requests.post(OAUTH + "/device/code", data={"client_id": c["client_id"], "scope": SCOPE}, timeout=20)
    if not r.ok:
        sys.exit(f"Google refused: {r.text}")
    d = r.json()
    print(f"Open {d['verification_url']} and enter this code: {d['user_code']}", flush=True)
    wait, end = d.get("interval", 5), time.time() + d["expires_in"]
    while time.time() < end:
        time.sleep(wait)
        r = requests.post(OAUTH + "/token", timeout=20, data={
            "client_id": c["client_id"], "client_secret": c["client_secret"], "device_code": d["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        if r.ok:
            break
        why = r.json().get("error")
        if why == "slow_down":
            wait += 5
        elif why != "authorization_pending":
            sys.exit(f"Not connected: {why}")
    else:
        sys.exit("Not connected: the code was not used in time.")
    got = r.json()
    head = {"Authorization": "Bearer " + got["access_token"]}
    title = os.environ.get("STORE_TITLE", "Media storage")
    # Connected before with the same account: go on with the folder from then
    r = requests.get(API + "/drive/v3/files", headers=head, timeout=30, params={
        "q": f"'root' in parents and name = '{title}' and mimeType = '{FOLDER}' and trashed = false", "fields": "files(id)"})
    r.raise_for_status()
    old = r.json()["files"]
    if old:
        root = old[0]["id"]
    else:
        r = requests.post(API + "/drive/v3/files", headers=head, json={"name": title, "mimeType": FOLDER}, timeout=30)
        r.raise_for_status()
        root = r.json()["id"]
    new = CONF.with_suffix(".new")
    new.touch(mode=0o600)
    new.write_text(json.dumps({"client_id": c["client_id"], "client_secret": c["client_secret"],
                               "refresh_token": got["refresh_token"], "root": root}))
    new.rename(CONF)
    print(f"Connected. The files go into the folder '{title}' in Google Drive.", flush=True)


def move_local():
    """Move what was uploaded to the disk before into the Drive. Can be stopped and run again."""
    from flask import Flask
    with Flask(__name__).app_context():             # fail() makes an answer for the page
        for p in sorted(FILES.rglob("*")):
            if not p.is_file():
                continue
            path, st = list(p.relative_to(FILES).parts), p.stat()
            r = begin(path, st.st_size, int(st.st_mtime))
            with open(p, "rb") as f:
                while not r.get("done"):
                    f.seek(r["offset"])
                    piece = f.read(32 * 1024 * 1024)
                    google("PUT", r["url"], ok=(200, 201, 308), allow_redirects=False, data=piece, timeout=300, headers={
                        "Content-Range": f"bytes {r['offset']}-{r['offset'] + len(piece) - 1}/{st.st_size}"})
                    r = begin(path, st.st_size, int(st.st_mtime))
            small = THUMBS / p.relative_to(FILES).parent / (p.name + ".jpg")
            if small.exists():
                small.rename(thumb_file(r["ref"]))
            p.unlink()
            print("Moved", "/".join(path), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] != ["connect"]:
        sys.exit(__doc__)
    connect(json.load(sys.stdin))
    move_local()
