"""
Tests for the media storage page: access, names, uploads that break off, previews and the trash.

    cd storage && .venv/bin/python -m unittest discover tests
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp())
(TMP / "pw").write_text("correct-horse-battery\n")
os.environ.update(STORE_DIR=str(TMP / "store"), STORE_PASSWORD_FILE=str(TMP / "pw"), STORE_INSECURE="1", STORE_RESERVE_GB="0")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
import local as store

H = {"X-Store": "1"}


class Base(unittest.TestCase):
    def setUp(self):
        self.c = app.app.test_client()
        self.assertEqual(self.c.post("/api/login", json={"password": "correct-horse-battery"}, headers=H).status_code, 200)

    def post(self, to, **body):
        return self.c.post("/api/" + to, json=body, headers=H)

    def put(self, uid, offset, data):
        return self.c.put(f"/api/upload/{uid}?offset={offset}", data=data, headers=H)

    def upload(self, path, data, at=1_700_000_000):
        r = self.post("upload", path=path, size=len(data), at=at).json
        return r if r.get("done") else self.put(r["id"], r["offset"], data).json

    def names(self, path=""):
        d = self.c.get("/api/list", query_string={"path": path}).json
        return sorted(f["name"] for f in d["folders"]), sorted(f["name"] for f in d["files"])


class Access(Base):
    def test_everything_needs_the_password(self):
        self.upload("secret.jpg", b"x")
        c = app.app.test_client()
        self.assertEqual(c.post("/api/login", json={"password": "wrong"}, headers=H).status_code, 403)
        self.assertEqual(c.post("/api/login", json={"password": "é"}, headers=H).status_code, 403)
        for path in ("/api/list", "/api/trash", "/file/secret.jpg", "/thumb/secret.jpg"):
            self.assertEqual(c.get(path).status_code, 401, path)
        for path in ("upload", "delete", "restore", "empty-trash", "mkdir"):
            self.assertEqual(c.post("/api/" + path, json={}, headers=H).status_code, 401, path)

    def test_other_websites_cannot_send_changes(self):
        self.assertEqual(self.c.post("/api/mkdir", json={"path": "x"}).status_code, 403)

    def test_names_cannot_leave_the_folder(self):
        for bad in ("../x", "a/../../x", "a/./b", "x\0", "a\nb", "y" * 241, "\ud800", 5, None, "", "/"):
            self.assertEqual(self.post("upload", path=bad, size=1, at=1).status_code, 400, repr(bad))
        for path in ("/file/../pw", "/file/%2e%2e/pw", "/file/..%2f..%2fpw", "/thumb/../pw"):
            self.assertIn(self.c.get(path).status_code, (400, 404), path)
        self.assertEqual(self.post("delete", refs=[""]).status_code, 404)
        self.assertEqual(self.post("restore", id="../files").status_code, 404)
        self.assertEqual(self.c.delete("/api/upload/" + "." * 32, headers=H).status_code, 404)


class Uploading(Base):
    def test_folders_and_same_names(self):
        self.assertEqual(self.upload("Party/Day 1/a.jpg", b"one")["ref"], "Party/Day 1/a.jpg")
        self.assertTrue(self.upload("Party/Day 1/a.jpg", b"one")["already"])
        self.assertEqual(self.upload("Party/Day 1/a.jpg", b"two", at=5)["ref"], "Party/Day 1/a (2).jpg")
        self.assertEqual(self.names("Party/Day 1")[1], ["a (2).jpg", "a.jpg"])
        self.assertEqual(self.c.get("/file/Party/Day 1/a.jpg").data, b"one")
        self.assertEqual(self.post("mkdir", path="Party").status_code, 409)
        self.assertTrue(self.upload("empty.txt", b"")["done"])

    def test_a_broken_upload_continues(self):
        uid = self.post("upload", path="big.mp4", size=10, at=7).json["id"]
        self.assertEqual(self.put(uid, 0, b"01234").json, {"offset": 5})
        again = self.post("upload", path="big.mp4", size=10, at=7).json
        self.assertEqual((again["id"], again["offset"]), (uid, 5))
        r = self.put(uid, 0, b"01234")                       # the same piece twice is not added twice
        self.assertEqual((r.status_code, r.json["offset"]), (409, 5))
        self.assertEqual(self.put(uid, 5, b"567890").status_code, 409)       # longer than the file
        self.assertTrue(self.put(uid, 5, b"56789").json["done"])
        self.assertEqual(self.c.get("/file/big.mp4").data, b"0123456789")
        self.assertEqual(list(store.UPLOADS.iterdir()), [])

    def test_a_full_disk_refuses(self):
        with mock.patch.object(store.shutil, "disk_usage", return_value=mock.Mock(free=100)):
            uid = self.post("upload", path="first", size=80, at=1).json["id"]
            r = self.post("upload", path="second", size=30, at=1)             # the first still needs its 80
            self.assertEqual((r.status_code, r.json["free"]), (507, 20))
            with mock.patch.object(store, "RESERVE", 90):
                self.assertEqual(self.put(uid, 0, b"x" * 80).status_code, 507)
        self.c.delete("/api/upload/" + uid, headers=H)


class Showing(Base):
    def test_uploaded_pages_never_run(self):
        for name in ("x.html", "x.svg", "x.js", "x.xml", "x", "x.jpg.html"):
            self.upload("t/" + name, b"<script>alert(1)</script>")
            r = self.c.get("/file/t/" + name)
            self.assertEqual((r.mimetype, r.headers["Content-Disposition"].split(";")[0]), ("application/octet-stream", "attachment"), name)
            self.assertIn("sandbox", r.headers["Content-Security-Policy"])
            self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")

    def test_video_can_be_opened_in_the_middle(self):
        self.upload("v.mp4", b"0123456789")
        r = self.c.get("/file/v.mp4", headers={"Range": "bytes=3-5"})
        self.assertEqual((r.status_code, r.data, r.mimetype), (206, b"345", "video/mp4"))
        self.assertIn("attachment", self.c.get("/file/v.mp4?dl=1").headers["Content-Disposition"])

    def test_small_pictures(self):
        self.upload("p.jpg", b"photo")
        self.assertEqual(self.c.put("/api/thumb?ref=p.jpg", data=b"<svg>", headers=H).status_code, 400)
        self.assertEqual(self.c.put("/api/thumb?ref=p.jpg", data=b"\xff\xd8\xffx", headers=H).status_code, 200)
        self.assertEqual(self.c.get("/thumb/p.jpg").data, b"\xff\xd8\xffx")


class Trash(Base):
    def test_delete_put_back_and_empty(self):
        self.upload("T/a.jpg", b"abc")
        self.upload("T/b.jpg", b"b")
        self.assertEqual(self.post("delete", refs=["T/a.jpg"]).status_code, 200)
        item = self.c.get("/api/trash").json["items"][0]
        self.assertEqual((item["path"], item["size"], item["folder"]), ("T/a.jpg", 3, False))
        self.upload("T/a.jpg", b"new")
        self.assertEqual(self.post("restore", id=item["id"]).json["path"], "T/a (2).jpg")
        self.post("delete", refs=["T"])
        self.assertNotIn("T", self.names()[0])
        ids = [i["id"] for i in self.c.get("/api/trash").json["items"]]
        self.assertEqual(self.post("empty-trash", ids=ids).status_code, 200)
        self.assertEqual(self.c.get("/api/trash").json["items"], [])


if __name__ == "__main__":
    unittest.main()
