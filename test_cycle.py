#!/usr/bin/env python3
"""End-to-end test with a fake Immich API. No real Immich needed.

  python3 test_cycle.py
"""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

TOOL = Path(__file__).with_name("immich_screenshot_album.py")


def asset(name, path="/photos/2026/", visibility="timeline", kind="IMAGE"):
    return {"originalFileName": name, "originalPath": path + name, "visibility": visibility, "type": kind}


ASSETS = {
    "s1": asset("Screenshot_20261206-101500.png"),
    "s2": asset("Captura de pantalla 2026-12-01.png"),
    "s3": asset("IMG_0001.PNG", path="/photos/Screenshots/"),           # by folder
    "s4": asset("Screenshot_20261101.png", visibility="archive"),       # already archived
    "p1": asset("IMG_20261206_101500.jpg"),                             # normal photo
    "p2": asset("myscreenshot.jpg"),                                    # word inside, not a marker
    "v1": asset("Screen_Recording_20261206.mp4", kind="VIDEO"),
    "v2": asset("Screenshot_video.mp4", kind="VIDEO"),                  # videos are left alone
}
ALBUMS = {}  # id -> {"albumName", "assets": set()}


class FakeImmich(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body=None):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if body is not None:
            self.wfile.write(json.dumps(body).encode())

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n)) if n else {}

    def do_GET(self):
        if self.path == "/api/users/me":
            return self.reply(200, {"name": "test"})
        if self.path == "/api/albums":
            return self.reply(200, [{"id": k, "albumName": v["albumName"]} for k, v in ALBUMS.items()])
        self.reply(404)

    def do_POST(self):
        b = self.body()
        if self.path == "/api/albums":
            aid = f"album{len(ALBUMS) + 1}"
            ALBUMS[aid] = {"albumName": b["albumName"], "assets": set()}
            return self.reply(201, {"id": aid, "albumName": b["albumName"]})
        # /api/search/metadata: contains, case-insensitive, like Immich
        items = []
        for k, v in ASSETS.items():
            if b.get("visibility") and v["visibility"] != b["visibility"]:
                continue
            if any(f in b and b[f].lower() not in v[f].lower() for f in ("originalFileName", "originalPath")):
                continue
            if "albumIds" in b and not all(k in ALBUMS[x]["assets"] for x in b["albumIds"]):
                continue
            items.append({"id": k, **v})
        self.reply(200, {"assets": {"items": items, "nextPage": None}})

    def do_PUT(self):
        b = self.body()
        if self.path.startswith("/api/albums/"):
            album = ALBUMS[self.path.split("/")[3]]
            out = [{"id": i, "success": i not in album["assets"],
                    **({} if i not in album["assets"] else {"error": "duplicate"})} for i in b["ids"]]
            album["assets"] |= set(b["ids"])
            return self.reply(200, out)
        if self.path == "/api/assets":
            for i in b["ids"]:
                ASSETS[i]["visibility"] = b["visibility"]
            return self.reply(204)
        self.reply(404)


def run(*args, env):
    r = subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True, env=env)
    print(f"$ {' '.join(args)}\n{r.stdout}{r.stderr}")
    return r


def main():
    srv = HTTPServer(("127.0.0.1", 0), FakeImmich)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    env = {**os.environ, "IMMICH_URL": f"http://127.0.0.1:{srv.server_port}", "IMMICH_API_KEY": "k"}
    ok = True

    def check(cond, what):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + what)
        ok &= cond

    run("plan", env=env)
    check(not ALBUMS and ASSETS["s1"]["visibility"] == "timeline", "plan changes nothing")

    r = run("apply", env=env)
    check(r.returncode == 0, "apply succeeds")
    album = next(iter(ALBUMS.values()), {"assets": set()})
    check(album.get("albumName") == "Screenshots", "album created")
    check(album["assets"] == {"s1", "s2", "s3", "s4"}, "only screenshots in the album")
    check(all(ASSETS[i]["visibility"] == "archive" for i in ("s1", "s2", "s3")), "screenshots archived")
    check(all(ASSETS[i]["visibility"] == "timeline" for i in ("p1", "p2", "v1", "v2")), "photos and videos untouched")

    r = run("apply", env=env)
    check(len(ALBUMS) == 1 and "to add to album 'Screenshots': 0" in r.stdout, "second run changes nothing")

    srv.shutdown()
    print("\nALL PASSED" if ok else "\nSOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
