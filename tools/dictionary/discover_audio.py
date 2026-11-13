#!/usr/bin/env python3
"""Discover extra Commons pronunciation recordings for the 2048 BIP-39 words.

Enumerates Commons File: pages by prefix (list=allpages, 500 per request) instead of
querying word by word, keeps only files whose word is exactly the BIP-39 word
(En-<acc>-<word>.<ext> and Lingua Libre "LL-Q1860 (eng)-<speaker>-<word>.<ext>"),
and writes the ones missing from audio_manifest.json to tools/dictionary/audio_extra.json.
It then merges them into audio_manifest.json and BIP39/Resources/dictionary.json.
build_dictionary.py merges audio_extra.json too, so rebuilding keeps them.

Run:  WIKIMEDIA_CONTACT is read from the environment (User-Agent only; never stored).
      python3 -I tools/dictionary/discover_audio.py
Then: python3 -I tools/dictionary/fetch_audio.py --download-dir <empty dir>
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORDS_FILE = REPO / "BIP39" / "Resources" / "english.txt"
DICT = REPO / "BIP39" / "Resources" / "dictionary.json"
MANIFEST = REPO / "tools" / "dictionary" / "audio_manifest.json"
EXTRA = REPO / "tools" / "dictionary" / "audio_extra.json"
UA_BASE = "BIP39OfflineDictionaryBuilder/1.0 (https://github.com/sunpark20/errorreport"
UA = UA_BASE + ") python-urllib"
API = "https://commons.wikimedia.org/w/api.php"
SLEEP = 1.0

FILE_ACC = {"us": "US", "uk": "UK", "gb": "UK", "au": "AU", "ca": "CA", "nz": "NZ",
            "ie": "IE", "in": "IN", "za": "ZA", "sg": "SG"}
EXT = r"(?:ogg|oga|opus|wav|mp3|flac)"
EN_RE = re.compile(rf"^En-({'|'.join(FILE_ACC)})-([^-]+)\.({EXT})$", re.I)
LL_RE = re.compile(rf"^LL-Q1860 \(eng\)-(.+)-([^-]+)\.({EXT})$", re.I)
RANK = {a: i for i, a in enumerate(["US", "UK", "AU", "CA", "NZ", "IN", "IE", "ZA", "SG"])}
LL_LABEL = "Audio"


def rank(label):
    if label == LL_LABEL:
        return 100
    return RANK.get(label, 50)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "audio"


def norm(name):
    name = name.strip().replace(" ", "_")
    return name[:1].upper() + name[1:]


def get(url, tries=8):
    delay = 2
    for _ in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) or e.code >= 500:
                wait = e.headers.get("Retry-After")
                time.sleep(min(int(wait), 900) + 1 if wait and wait.isdigit() else delay)
                delay = min(delay * 2, 60)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise RuntimeError("giving up on a request")


def enumerate_prefix(prefix):
    cont, n = {}, 0
    while True:
        q = {"action": "query", "list": "allpages", "apnamespace": 6, "apprefix": prefix,
             "aplimit": 500, "apfilterredir": "nonredirects", "format": "json", "formatversion": 2}
        q.update(cont)
        data = json.loads(get(API + "?" + urllib.parse.urlencode(q)))
        for p in data["query"]["allpages"]:
            n += 1
            yield p["title"][len("File:"):]
        cont = data.get("continue")
        if not cont:
            break
        cont = {k: v for k, v in cont.items() if k != "continue"} | {"continue": data["continue"]["continue"]}
        time.sleep(SLEEP)
    print(f"prefix {prefix!r}: {n} files", flush=True)


def main():
    global UA
    contact = os.environ.get("WIKIMEDIA_CONTACT", "").strip()
    UA = UA_BASE + (f"; {contact}" if contact else "") + ") python-urllib"

    words = WORDS_FILE.read_text(encoding="utf-8").split()
    wordset = set(words)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    extra = json.loads(EXTRA.read_text(encoding="utf-8")) if EXTRA.exists() else {}
    known = {norm(v["file"]).lower() for v in {**manifest, **extra}.values()}

    prefixes = []
    for acc in FILE_ACC:
        prefixes += [f"En-{acc}-", f"En-{acc.upper()}-"]
    prefixes.append("LL-Q1860 (eng)-")

    found = {}  # normalised file name -> (word, label, speaker)
    for pre in prefixes:
        for title in enumerate_prefix(pre):
            fname = title.replace(" ", "_")
            m = EN_RE.match(title)
            if m:
                word, label = m.group(2).lower(), FILE_ACC[m.group(1).lower()]
            else:
                m = LL_RE.match(title)
                if not m:
                    continue
                word, label = m.group(2).lower(), LL_LABEL
            if word in wordset:
                found[norm(fname)] = (word, label, title)
        time.sleep(SLEEP)

    used = set(manifest) | set(extra)
    added = 0
    for key in sorted(found, key=lambda k: (found[k][0], rank(found[k][1]), k)):
        word, label, title = found[key]
        if key.lower() in known:
            continue
        base = f"{word}-{slug(label)}"
        name, n = f"{base}.m4a", 1
        while name in used:
            n += 1
            name = f"{base}-{n}.m4a"
        used.add(name)
        extra[name] = {"file": title, "accent": label, "word": word}
        known.add(key.lower())
        added += 1
    EXTRA.write_text(json.dumps(extra, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print("new files discovered:", added, "total extra:", len(extra), flush=True)

    # merge into manifest + dictionary (idempotent)
    data = json.loads(DICT.read_text(encoding="utf-8"))
    for name, v in extra.items():
        manifest.setdefault(name, {"file": v["file"], "accent": v["accent"]})
        entry = data[v["word"]]
        if not any(a["f"] == name for a in entry["audio"]):
            entry["audio"].append({"a": v["accent"], "f": name})
    for e in data.values():
        e["audio"].sort(key=lambda a: (rank(a["a"]), len(a["f"]), a["f"]))  # stable
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    DICT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
