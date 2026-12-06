#!/usr/bin/env python3
"""immich-screenshot-album: keep screenshots out of your Immich timeline.

Screenshots (tickets, chats, menus, boarding passes) pile up in the timeline and
in "On this day" memories next to the family photos. Immich has no screenshot
filter. This tool:

  1. finds your screenshots by file name or folder (Screenshot_..., Captura de
     pantalla..., Bildschirmfoto..., .../Screenshots/...),
  2. puts them in an album ("Screenshots" by default, created if missing),
  3. archives them, so they leave the timeline and memories but stay in the
     album and in search.

  plan   (default) show what would change. Changes nothing.
  apply  do it. Safe to run every night: it only touches what is missing.

It never deletes anything. To bring a screenshot back to the timeline, unarchive
it in Immich; the next run will archive it again unless you also remove it from
the album and rename it, or use --no-archive.

Configuration (flags or environment variables):
  IMMICH_URL        e.g. http://immich.local:2283   (--url)
  IMMICH_API_KEY    API key of the photos' owner     (--key-file to read it from a file)
                    Permissions: asset.read, asset.update, album.read, album.create,
                    albumAsset.create
  --album NAME      album name (default: Screenshots)
  --pattern TEXT    file-name or folder word that marks a screenshot. Repeatable;
                    replaces the default list.
  --no-archive      only fill the album, leave the timeline alone

Python 3.9+ standard library only. Tested with Immich v3.3.5.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

PAGE = 1000
BATCH = 500
# Default names phones and computers give to screenshots, in a few languages
PATTERNS = ["screenshot", "screen shot", "captura", "capture d", "bildschirmfoto",
            "schermafbeelding", "schermata", "skjermbilde", "skärmbild", "zrzut ekranu"]


class Immich:
    def __init__(self, url, key):
        self.api = url.rstrip("/") + "/api"
        self.key = key

    def call(self, method, path, body=None):
        req = urllib.request.Request(
            self.api + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"x-api-key": self.key, "Content-Type": "application/json",
                     "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            sys.exit(f"Immich API {method} {path}: HTTP {e.code} {e.read().decode()[:200]}")

    def search(self, **filters):
        """All assets matching a metadata search, page by page."""
        page = 1
        while page:
            r = self.call("POST", "/search/metadata", {**filters, "page": page, "size": PAGE})
            yield from r["assets"]["items"]
            page = int(r["assets"]["nextPage"]) if r["assets"].get("nextPage") else None


def matcher(patterns):
    """A file is a screenshot if a pattern starts its name (or follows _ - space),
    or names one of its folders."""
    words = "|".join(re.escape(p) for p in patterns)
    name = re.compile(rf"(^|[_\-\s.])({words})", re.IGNORECASE)
    folder = re.compile(rf"/({words})[^/]*/", re.IGNORECASE)
    return lambda a: bool(name.search(a.get("originalFileName") or "")
                          or folder.search(a.get("originalPath") or ""))


def find_screenshots(immich, patterns):
    is_screenshot = matcher(patterns)
    found = {}
    for p in patterns:
        for field in ("originalFileName", "originalPath"):
            for visibility in ("timeline", "archive"):
                for a in immich.search(**{field: p}, visibility=visibility):
                    if a.get("type") == "IMAGE" and is_screenshot(a):
                        found[a["id"]] = a
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", nargs="?", default="plan", choices=["plan", "apply"])
    ap.add_argument("--url", default=os.environ.get("IMMICH_URL"))
    ap.add_argument("--key-file")
    ap.add_argument("--album", default="Screenshots")
    ap.add_argument("--pattern", action="append", dest="patterns")
    ap.add_argument("--no-archive", action="store_true")
    a = ap.parse_args()

    key = open(a.key_file).read().strip() if a.key_file else os.environ.get("IMMICH_API_KEY")
    if not a.url or not key:
        sys.exit("Set IMMICH_URL and IMMICH_API_KEY (or --url and --key-file)")
    immich = Immich(a.url, key)
    me = immich.call("GET", "/users/me")
    print(f"Immich user: {me.get('name') or me.get('email')}")

    shots = find_screenshots(immich, [p.lower() for p in (a.patterns or PATTERNS)])
    albums = immich.call("GET", "/albums") or []   # own albums only
    album = next((x for x in albums if x["albumName"] == a.album), None)
    in_album = set()
    if album:
        for visibility in ("timeline", "archive"):
            in_album |= {x["id"] for x in immich.search(albumIds=[album["id"]], visibility=visibility)}

    to_add = sorted(i for i in shots if i not in in_album)
    to_archive = [] if a.no_archive else sorted(
        i for i, x in shots.items() if x.get("visibility", "timeline") == "timeline")
    print(f"Screenshots found: {len(shots)}")
    print(f"  to add to album '{a.album}'{'' if album else ' (will be created)'}: {len(to_add)}")
    print(f"  to archive (leave the timeline): {len(to_archive)}")
    for i in to_add[:10]:
        print(f"    {shots[i].get('originalFileName')}")
    if len(to_add) > 10:
        print(f"    ... and {len(to_add) - 10} more")

    if a.command == "plan":
        print("\nPlan only, nothing changed. Run with 'apply' to do it.")
        return

    if to_add:
        if not album:
            album = immich.call("POST", "/albums", {
                "albumName": a.album, "description": "Filled by immich-screenshot-album"})
        failed = 0
        for k in range(0, len(to_add), BATCH):
            r = immich.call("PUT", f"/albums/{album['id']}/assets", {"ids": to_add[k:k + BATCH]})
            failed += sum(1 for x in r or [] if not x.get("success") and x.get("error") != "duplicate")
        print(f"Added to album: {len(to_add) - failed}" + (f", failed: {failed}" if failed else ""))
        if failed:
            sys.exit("Some screenshots could not be added; nothing archived.")

    # Archive only after they are safely in the album, so none disappears
    for k in range(0, len(to_archive), BATCH):
        immich.call("PUT", "/assets", {"ids": to_archive[k:k + BATCH], "visibility": "archive"})
    if to_archive:
        print(f"Archived: {len(to_archive)}")
    print("Done.")


if __name__ == "__main__":
    main()
