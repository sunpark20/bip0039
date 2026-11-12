#!/usr/bin/env python3
"""Download Commons pronunciation recordings, convert to m4a, write credits.

Reads  tools/dictionary/audio_manifest.json   (made by build_dictionary.py)
Writes BIP39/Resources/Audio/*.m4a
       BIP39/Resources/Audio-CREDITS.json
and removes audio entries whose download/conversion failed from
BIP39/Resources/dictionary.json (so it only references existing files).

Originals are cached in --download-dir (untrusted data; keep it a dedicated,
empty directory) and run with: python3 -I tools/dictionary/fetch_audio.py
The script is resumable: existing downloads / m4a files / credits are reused.
"""
import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MANIFEST = REPO / "tools" / "dictionary" / "audio_manifest.json"
AUDIO_DIR = REPO / "BIP39" / "Resources" / "Audio"
CREDITS = REPO / "BIP39" / "Resources" / "Audio-CREDITS.json"
DICT = REPO / "BIP39" / "Resources" / "dictionary.json"
UA_BASE = "BIP39OfflineDictionaryBuilder/1.0 (https://github.com/sunpark20/errorreport"
UA = UA_BASE + ") python-urllib"  # main() appends "; $WIKIMEDIA_CONTACT" if that env var is set
API = "https://commons.wikimedia.org/w/api.php"


def norm(name):
    name = name.strip().replace(" ", "_")
    return name[:1].upper() + name[1:]


def local_name(name):
    return hashlib.md5(name.encode()).hexdigest() + Path(name).suffix.lower()


def get(url, tries=8):
    delay = 2
    for attempt in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            if e.code in (429, 503) or e.code >= 500:
                wait = e.headers.get("Retry-After")
                time.sleep(min(int(wait), 900) + 1 if wait and wait.isdigit() else delay)
                delay = min(delay * 2, 60)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise RuntimeError("giving up: " + url)


def plain(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def fetch_meta(names):
    """Map normalised file name -> {artist, license, url, direct} via the Commons API."""
    out = {}
    names = sorted(names)
    for i in range(0, len(names), 50):
        batch = names[i:i + 50]
        titles = "|".join("File:" + n.replace("_", " ") for n in batch)
        q = urllib.parse.urlencode({
            "action": "query", "prop": "imageinfo", "iiprop": "extmetadata|url",
            "titles": titles, "redirects": 1, "format": "json", "formatversion": 2})
        data = json.loads(get(API + "?" + q))["query"]
        alias = {}
        for key in ("normalized", "redirects"):
            for m in data.get(key, []):
                alias[m["from"]] = m["to"]
        pages = {p["title"]: p for p in data.get("pages", [])}
        for n in batch:
            t = "File:" + n.replace("_", " ")
            for _ in range(4):
                t = alias.get(t, t)
            p = pages.get(t)
            if not p or not p.get("imageinfo"):
                continue
            info = p["imageinfo"][0]
            md = info.get("extmetadata", {})
            val = lambda k: md.get(k, {}).get("value", "")
            artist = plain(val("Artist")) or plain(val("Credit"))
            out[n] = {
                "artist": artist,
                "license": plain(val("LicenseShortName")) or plain(val("UsageTerms")),
                "url": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(p["title"].replace(" ", "_")),
                "direct": info.get("url", ""),
            }
        print(f"metadata {min(i + 50, len(names))}/{len(names)}", flush=True)
    return out


def download(name, dest, direct, lock_counter):
    if dest.exists() and dest.stat().st_size > 0:
        return True
    h = hashlib.md5(name.encode()).hexdigest()
    url = f"https://upload.wikimedia.org/wikipedia/commons/{h[0]}/{h[:2]}/{urllib.parse.quote(name)}"
    try:
        try:
            body = get(url)
        except urllib.error.HTTPError as e:
            if e.code == 404 and direct:
                body = get(direct)
            else:
                raise
    except Exception as e:  # noqa: BLE001
        print("download failed:", name, repr(e)[:120], flush=True)
        return False
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(body)
    tmp.rename(dest)
    time.sleep(0.4)
    with lock_counter[0]:
        lock_counter[1] += 1
        if lock_counter[1] % 25 == 0:
            print("downloaded", lock_counter[1], flush=True)
    return True


def convert(src, dst):
    tmp = dst.with_name(dst.stem + ".tmp.m4a")
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-vn",
         "-ac", "1", "-c:a", "aac", "-b:a", "48k", str(tmp)],
        capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        print("convert failed:", src.name, r.stderr.strip()[:120], flush=True)
        return False
    tmp.rename(dst)
    return True


def main():
    global UA
    contact = os.environ.get("WIKIMEDIA_CONTACT", "").strip()
    UA = UA_BASE + (f"; {contact}" if contact else "") + ") python-urllib"
    ap = argparse.ArgumentParser()
    ap.add_argument("--download-dir", required=True, help="dedicated empty dir for untrusted originals")
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    dl = Path(args.download_dir)
    dl.mkdir(parents=True, exist_ok=True)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    originals = sorted({norm(v["file"]) for v in manifest.values()})
    print("manifest entries:", len(manifest), "unique originals:", len(originals), flush=True)

    meta_cache = dl / "_meta.json"  # written by this script only
    meta = json.loads(meta_cache.read_text()) if meta_cache.exists() else {}
    missing = [n for n in originals if n not in meta]
    if missing:
        meta.update(fetch_meta(missing))
        meta_cache.write_text(json.dumps(meta))

    counter = [threading.Lock(), 0]
    todo = [n for n in originals if not all(
        (AUDIO_DIR / out).exists() for out, v in manifest.items() if norm(v["file"]) == n)]
    ok = {}

    def work(n):
        dest = dl / local_name(n)
        ok[n] = download(n, dest, meta.get(n, {}).get("direct"), counter)

    with ThreadPoolExecutor(max_workers=min(args.workers, 2)) as pool:
        list(pool.map(work, todo))

    failures = []
    credits = json.loads(CREDITS.read_text(encoding="utf-8")) if CREDITS.exists() else {}
    for out, v in sorted(manifest.items()):
        n = norm(v["file"])
        dst = AUDIO_DIR / out
        if not dst.exists():
            src = dl / local_name(n)
            if not (src.exists() and convert(src, dst)):
                failures.append(out)
                continue
        m = meta.get(n, {})
        credits[out] = {
            "file": n.replace("_", " "),
            "artist": m.get("artist", ""),
            "license": m.get("license", ""),
            "url": m.get("url") or "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(n),
        }
    credits = {k: v for k, v in credits.items() if k in manifest and k not in failures}
    CREDITS.write_text(json.dumps(credits, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")

    # keep dictionary.json consistent with the files that really exist
    data = json.loads(DICT.read_text(encoding="utf-8"))
    removed = 0
    for e in data.values():
        keep = [a for a in e["audio"] if (AUDIO_DIR / a["f"]).exists()]
        removed += len(e["audio"]) - len(keep)
        e["audio"] = keep
    DICT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("m4a files:", len(list(AUDIO_DIR.glob("*.m4a"))), "failures:", len(failures),
          "removed refs:", removed, flush=True)
    if failures:
        print("failed:", failures)
    sys.exit(0)


if __name__ == "__main__":
    main()
