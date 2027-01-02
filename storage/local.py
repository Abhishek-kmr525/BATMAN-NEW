"""Keeps the files on the server's own disk, as normal files in normal folders (STORE_DIR/files)."""

import hashlib
import json
import mimetypes
import os
import secrets
import shutil
import threading
import time

from flask import Blueprint, abort, jsonify, request, send_file

from common import (FILE_CSP, FILES, INLINE, KEEP_UNFINISHED, ROOT, THUMBS, TRASH, UPLOADS, body, fail, parts, thumb_data,
                    upload_wish)

RESERVE = int(float(os.environ.get("STORE_RESERVE_GB", "8")) * 1e9)
MAX_CHUNK = 64 * 1024 * 1024
BLOCK = 1024 * 1024
LOCK = threading.Lock()       # held only for moments: choosing a name, writing one block
WRITER = {}                   # upload id -> the request that may write to it now
CONNECT = ""                  # the browser only talks to this page
bp = Blueprint("store", __name__)


def existing(path):
    p = FILES.joinpath(*parts(path))
    if p == FILES or not p.exists():
        fail(404, "Not found")
    return p


def thumb_of(path):
    rel = path.relative_to(FILES)
    return THUMBS / rel.parent / (rel.name + ".jpg")


def free_name(p):
    """p, or 'name (2).ext' and so on when that name is taken."""
    n, q = 2, p
    while q.exists():
        q = p.with_name(f"{p.stem} ({n}){p.suffix}")
        n += 1
    return q


def space_left(but=None):
    """Bytes that can still be uploaded: the reserve and what running uploads still need are not free."""
    waiting = 0
    for meta in UPLOADS.glob("*.json"):
        if meta.stem == but:
            continue
        try:
            part = meta.with_suffix(".part")
            waiting += max(0, json.loads(meta.read_text())["size"] - part.stat().st_size)
        except (OSError, ValueError, KeyError):
            pass              # finished this moment
    return max(0, shutil.disk_usage(ROOT).free - RESERVE - waiting)


# ---------------------------------------------------------------- folders

@bp.get("/api/list")
def listing():
    folder = FILES.joinpath(*parts(request.args.get("path", "")))
    if not folder.is_dir():
        fail(404, "This folder is not there any more")
    rel = folder.relative_to(FILES)
    thumbs = THUMBS / rel
    have = {e.name for e in os.scandir(thumbs)} if thumbs.is_dir() else set()
    folders, files = [], []
    for e in os.scandir(folder):
        st = e.stat(follow_symlinks=False)
        if e.is_dir(follow_symlinks=False):
            folders.append({"ref": str(rel / e.name), "name": e.name, "at": int(st.st_mtime)})
        elif e.is_file(follow_symlinks=False):
            files.append({"ref": str(rel / e.name), "name": e.name, "size": st.st_size, "at": int(st.st_mtime), "thumb": e.name + ".jpg" in have})
    return jsonify(folders=folders, files=files, free=space_left())


@bp.post("/api/mkdir")
def mkdir():
    p = parts(body().get("path"))
    if not p:
        fail(400, "Give the folder a name")
    try:
        FILES.joinpath(*p).mkdir(parents=True)
    except (FileExistsError, NotADirectoryError):
        fail(409, "That name is already used here")
    return jsonify(ok=True)


# ---------------------------------------------------------------- upload

def upload_files(uid):
    if len(uid) != 32 or any(c not in "0123456789abcdef" for c in uid):
        abort(404)
    return UPLOADS / f"{uid}.json", UPLOADS / f"{uid}.part"


def finish(uid, meta):
    """Put a complete upload into its folder. Called with LOCK held."""
    info, part = upload_files(uid)
    target = FILES.joinpath(*meta["path"])
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, NotADirectoryError):
        fail(409, "A file already has the name of this folder")
    target = free_name(target)
    with open(part, "rb+") as f:
        os.fsync(f.fileno())
    os.utime(part, (time.time(), meta["at"]))
    os.rename(part, target)
    info.unlink()
    WRITER.pop(uid, None)
    thumb_of(target).unlink(missing_ok=True)
    return jsonify(done=True, ref=str(target.relative_to(FILES)))


@bp.post("/api/upload")
def upload_start():
    """Begin an upload, or find out where an earlier one of the same file stopped."""
    path, size, at = upload_wish()
    target = FILES.joinpath(*path)
    uid = hashlib.sha256(json.dumps([path, size, at]).encode()).hexdigest()[:32]
    info, part = upload_files(uid)
    for old in UPLOADS.iterdir():
        try:
            if old.stem != uid and time.time() - old.stat().st_mtime > KEEP_UNFINISHED and \
                    time.time() - old.with_suffix(".part").stat().st_mtime > KEEP_UNFINISHED:
                old.unlink()
        except FileNotFoundError:
            pass
    if target.is_file():
        st = target.stat()
        if st.st_size == size and int(st.st_mtime) == at:
            return jsonify(done=True, already=True, ref="/".join(path))
    have = part.stat().st_size if part.exists() else 0
    left = space_left(but=uid)
    if size - have > left:
        fail(507, "Not enough space", free=left)
    with LOCK:
        if not info.exists():
            part.touch()
            info.write_text(json.dumps({"path": path, "size": size, "at": at}))
        if size == 0:
            return finish(uid, {"path": path, "at": at})
    return jsonify(id=uid, offset=part.stat().st_size)


@bp.put("/api/upload/<uid>")
def upload_chunk(uid):
    """Add one piece. A piece that breaks off keeps what arrived; the next request continues from there."""
    info, part = upload_files(uid)
    length = request.content_length
    if not length or length > MAX_CHUNK:
        fail(400, "Bad piece")
    me = object()
    try:
        offset = int(request.args["offset"])
        meta = json.loads(info.read_text())
    except (KeyError, ValueError):
        fail(400, "Bad piece")
    except FileNotFoundError:
        fail(404, "This upload is not known any more")
    if shutil.disk_usage(ROOT).free - length < RESERVE:
        fail(507, "Not enough space", free=0)
    with LOCK:
        have = part.stat().st_size if part.exists() else 0
        if offset != have or have + length > meta["size"]:
            fail(409, "Continue from another place", offset=have)
        WRITER[uid] = me      # an older request for this file that still hangs may not write any more
    left = length
    while left:
        data = request.stream.read(min(BLOCK, left))
        if not data:
            fail(400, "The piece broke off")
        with LOCK:
            if WRITER.get(uid) is not me:
                fail(409, "Continued by another request", offset=part.stat().st_size if part.exists() else 0)
            with open(part, "ab") as f:
                f.write(data)
        left -= len(data)
    with LOCK:
        if WRITER.get(uid) is not me:
            fail(409, "Continued by another request", offset=part.stat().st_size if part.exists() else 0)
        have = part.stat().st_size
        if have == meta["size"]:
            return finish(uid, meta)
    return jsonify(offset=have)


@bp.delete("/api/upload/<uid>")
def upload_cancel(uid):
    info, part = upload_files(uid)
    with LOCK:
        WRITER.pop(uid, None)
        info.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
    return jsonify(ok=True)


@bp.put("/api/thumb")
def thumb_put():
    target = existing(request.args.get("ref", ""))
    if not target.is_file():
        fail(400, "Bad picture")
    data = thumb_data()
    t = thumb_of(target)
    t.parent.mkdir(parents=True, exist_ok=True)
    t.write_bytes(data)
    return jsonify(ok=True)


# ---------------------------------------------------------------- show and download

def serve(path, kind, **how):
    r = send_file(path, mimetype=kind, conditional=True, **how)
    r.headers["Content-Security-Policy"] = FILE_CSP
    return r


@bp.get("/thumb/<path:path>")
def thumb_get(path):
    t = thumb_of(existing(path))
    if not t.is_file():
        abort(404)
    r = serve(t, "image/jpeg")
    r.headers["Cache-Control"] = "private, max-age=31536000"
    return r


@bp.get("/file/<path:path>")
def file_get(path):
    p = existing(path)
    if not p.is_file():
        abort(404)
    kind = INLINE.get(p.suffix[1:].lower())
    if kind and "dl" not in request.args:
        r = serve(p, kind)
    else:
        r = serve(p, mimetypes.guess_type(p.name)[0] if p.suffix.lower() == ".pdf" else "application/octet-stream",
                  as_attachment=True, download_name=p.name)
    r.headers["Cache-Control"] = "private, no-cache"
    return r


# ---------------------------------------------------------------- trash

def trash_item(tid):
    if not isinstance(tid, str) or not tid.replace("-", "").isalnum():
        fail(404, "Not found")
    d = TRASH / tid
    try:
        return d, json.loads((d / "about.json").read_text())
    except (OSError, ValueError):
        fail(404, "Not found")


@bp.post("/api/delete")
def delete():
    paths = body().get("refs")
    if not isinstance(paths, list) or not paths:
        fail(400, "Nothing chosen")
    for path in paths:
        p = existing(path)
        d = TRASH / f"{int(time.time() * 1000)}-{secrets.token_hex(4)}"
        d.mkdir()
        size = p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
        (d / "about.json").write_text(json.dumps({"path": str(p.relative_to(FILES)), "folder": p.is_dir(),
                                                  "size": size, "at": int(time.time())}))
        os.rename(p, d / "item")
    return jsonify(ok=True)


@bp.get("/api/trash")
def trash():
    items = []
    for d in sorted(TRASH.iterdir(), reverse=True):
        try:
            items.append({"id": d.name, **json.loads((d / "about.json").read_text())})
        except (OSError, ValueError):
            pass
    return jsonify(items=items, free=space_left())


@bp.post("/api/restore")
def restore():
    d, about = trash_item(body().get("id"))
    with LOCK:
        target = FILES.joinpath(*parts(about["path"]))
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
        except (FileExistsError, NotADirectoryError):
            fail(409, "A file now has the name of its folder")
        target = free_name(target)
        os.rename(d / "item", target)
    shutil.rmtree(d)
    return jsonify(ok=True, path=str(target.relative_to(FILES)))


@bp.post("/api/empty-trash")
def empty_trash():
    """Delete forever: what was in the trash when the page showed it, nothing that came in since."""
    for tid in body().get("ids") or []:
        d, about = trash_item(tid)
        shutil.rmtree(d)
        gone = FILES.joinpath(*parts(about["path"]))
        if not gone.exists():
            thumb_of(gone).unlink(missing_ok=True)
            shutil.rmtree(THUMBS / gone.relative_to(FILES), ignore_errors=True)
    return jsonify(ok=True, free=space_left())
