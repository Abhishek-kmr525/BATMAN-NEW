"""What the page itself and both ways of keeping files (local.py, drive.py) share."""

import os
import unicodedata
from pathlib import Path

from flask import abort, jsonify, request

ROOT = Path(os.environ["STORE_DIR"]).resolve()
FILES, THUMBS, UPLOADS, TRASH = (ROOT / n for n in ("files", "thumbs", "uploads", "trash"))
for d in (FILES, THUMBS, UPLOADS, TRASH):
    d.mkdir(parents=True, exist_ok=True)
MAX_THUMB = 300 * 1024
KEEP_UNFINISHED = 30 * 86400
FILE_CSP = "default-src 'none'; sandbox"

# Only these are ever shown by the browser itself. Everything else, HTML and SVG included, is a download:
# this page shares its address with another portal, so an uploaded file must never run as a page there.
INLINE = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp",
    "avif": "image/avif", "bmp": "image/bmp", "heic": "image/heic", "heif": "image/heif",
    "mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm", "mkv": "video/x-matroska",
    "3gp": "video/3gpp", "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac", "wav": "audio/wav",
    "ogg": "audio/ogg", "flac": "audio/flac",
}


def fail(code, text, **more):
    r = jsonify(error=text, **more)
    r.status_code = code
    abort(r)


def body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def parts(path):
    """'a/b/c.jpg' as a checked list. Nothing in it can leave the folder it is joined to."""
    if not isinstance(path, str):
        fail(400, "Bad name")
    out = [p for p in unicodedata.normalize("NFC", path).split("/") if p]      # Macs spell é in two characters
    for p in out:
        try:
            size = len(p.encode())
        except UnicodeEncodeError:
            fail(400, "Bad name")
        if p in (".", "..") or size > 240 or any(ord(c) < 32 for c in p):
            fail(400, "This name can't be used")
    if len(out) > 30 or sum(len(p.encode()) + 1 for p in out) > 3000:
        fail(400, "This folder path is too long")
    return out


def upload_wish():
    """The file the browser wants to upload: checked path, size and date."""
    b = body()
    path, size, at = parts(b.get("path")), b.get("size"), b.get("at")
    if not path or type(size) is not int or size < 0 or type(at) is not int or not 0 <= at < 1 << 33:
        fail(400, "Bad upload")
    return path, size, at


def thumb_data():
    """A small picture the browser sent, if it is one."""
    if not request.content_length or request.content_length > MAX_THUMB:
        fail(400, "Bad picture")
    data = request.get_data()
    if not data.startswith(b"\xff\xd8\xff"):
        fail(400, "Bad picture")
    return data
