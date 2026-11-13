#!/usr/bin/env python3
"""Build the offline English-English dictionary for the 2048 BIP-39 words.

Reads English Wiktionary wikitext straight from a local multistream dump
(index + pages, no network) and writes:

  BIP39/Resources/dictionary.json        minified dictionary
  tools/dictionary/audio_manifest.json   output m4a name -> Commons file + accent
  (also merges tools/dictionary/audio_extra.json from discover_audio.py)

Usage:
  python3 -I tools/dictionary/build_dictionary.py [--dump-dir DIR] [--raw-cache FILE]

Schema of dictionary.json:
  {"<word>": {"ipa":[{"a":"US","v":"/../"}],
              "audio":[{"a":"US","f":"word-us.m4a"}],
              "pos":[{"name":"Noun","senses":[{"d":"...","ex":["..."],
                                              "q":[{"t":"...","src":"..."}]}]}]}}
"""
import argparse
import bz2
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORDS_FILE = REPO / "BIP39" / "Resources" / "english.txt"
OUT_JSON = REPO / "BIP39" / "Resources" / "dictionary.json"
MANIFEST = REPO / "tools" / "dictionary" / "audio_manifest.json"
EXTRA = REPO / "tools" / "dictionary" / "audio_extra.json"  # made by discover_audio.py
DEFAULT_DUMP_DIR = Path.home() / "0.code" / "bip39-wiktionary" / ".cache"

POS_NAMES = {
    "noun", "verb", "adjective", "adverb", "preposition", "conjunction", "pronoun",
    "interjection", "determiner", "numeral", "particle", "article", "prefix", "suffix",
    "proper noun", "phrase", "contraction", "letter", "symbol", "number", "proverb",
    "postposition", "initialism", "acronym", "abbreviation", "infix", "interfix",
    "circumfix", "affix", "idiom", "participle", "combining form", "root",
    "punctuation mark", "diacritical mark", "character", "counter", "classifier",
    "ordinal number", "cardinal number", "prepositional phrase", "verb phrase",
    "adverbial phrase", "adjective phrase", "noun phrase", "predicative", "pronominal adverb",
}

# ---------------------------------------------------------------- text cleaning

TOK_RE = re.compile(r"\x01(\d+)\x01")
TPL_RE = re.compile(r"\{\{([^{}]*)\}\}")
LINK_RE = re.compile(r"\[\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\]")
UX_NAMES = {"ux", "uxi", "usex", "ux-lite", "example"}
LB_NAMES = {"lb", "lbl", "label", "context", "ib", "cx"}
QUAL_NAMES = {"q", "qual", "qualifier", "i", "qf", "a", "accent", "q-lite", "qualifier-lite"}
LINK_NAMES = {"l", "link", "ll", "m", "mention", "l-self", "m-self", "l-lite", "m-lite", "l-en", "m-en"}
TEXT_NAMES = {"gloss", "gl", "non-gloss", "n-g", "ng", "non-gloss definition", "nongloss",
              "taxlink", "taxfmt", "vern", "sup", "sub", "smallcaps", "small caps", "sc", "pron"}
LB_CONNECTORS = {"and", "or", "also", "with", "by", "except", "outside", "in", "from",
                 "of", "to", "than", "since", "before", "after", "now", "chiefly"}
FORM_ALIASES = {
    "alt form": "alternative form of", "alt form of": "alternative form of",
    "altform": "alternative form of", "alt sp": "alternative spelling of",
    "alt spelling": "alternative spelling of", "alt case": "alternative case form of",
    "altcaps": "alternative case form of", "short for": "short for",
    "only used in": "only used in", "misspelling": "misspelling of",
    "initialism": "initialism of", "abbreviation": "abbreviation of",
    "contraction": "contraction of", "clipping": "clipping of", "ellipsis": "ellipsis of",
    "acronym": "acronym of", "pl of": "plural of", "inflection of": "inflection of",
    "infl of": "inflection of", "syn of": "synonym of",
}
SPECIAL = {",": ",", "...": "…", "…": "…", "nbsp": " ", "sp": " ", "ndash": "–", "mdash": "—",
           "ellipsis": "…", "zwj": "", "zwnj": ""}


def split_params(inner):
    parts = inner.split("|")
    name = parts[0].strip().lower().replace("_", " ")
    pos, named = [], {}
    for p in parts[1:]:
        m = re.match(r"^\s*([A-Za-z][A-Za-z0-9_-]*)\s*=(.*)$", p, re.S)
        if m:
            named[m.group(1).lower()] = m.group(2).strip()
        else:
            pos.append(p.strip())
    return name, pos, named


def labels(items):
    s, prev_conn, space = "", True, False
    first = True
    for it in items:
        if not it:
            continue
        if it == "_":
            space = True
            continue
        if first:
            s = it
        elif space or prev_conn or it in LB_CONNECTORS:
            s += " " + it
        else:
            s += ", " + it
        first = False
        prev_conn = it in LB_CONNECTORS
        space = False
    return f"({s}) " if s else ""


def handle(inner, toks):
    """Render one innermost template. UX/quote templates become tokens."""
    n, pos, named = split_params(inner)
    if n in UX_NAMES:
        toks.append(("ux", pos, named))
        return f"\x01{len(toks) - 1}\x01"
    if n.startswith("quote-") or n in ("quote", "quotation"):
        toks.append(("quote", pos, named))
        return f"\x01{len(toks) - 1}\x01"
    if n in LB_NAMES:
        return labels(pos[1:])
    if n in QUAL_NAMES:
        items = [p for p in pos if p]
        return f"({', '.join(items)}) " if items else ""
    if n in LINK_NAMES:
        alt = named.get("alt") or (pos[2] if len(pos) > 2 else "") or (pos[1] if len(pos) > 1 else "")
        return alt.lstrip("*")
    if n in ("w", "wp"):
        if len(pos) > 1 and pos[1]:
            return pos[1]
        return pos[0] if pos else ""
    if n in TEXT_NAMES:
        return pos[0] if pos else ""
    if n == "sense":
        return f"({pos[0]}) " if pos and pos[0] else ""
    if n == "lang":
        return pos[1] if len(pos) > 1 else ""
    if n == "frac":
        if len(pos) >= 2:
            return f"{pos[0]}/{pos[1]}" if len(pos) == 2 else f"{pos[0]} {pos[1]}/{pos[2]}"
        return f"1/{pos[0]}" if pos else ""
    if n == "&lit":
        return "Used other than figuratively or idiomatically: see " + ", ".join(p for p in pos[1:] if p)
    if n in SPECIAL:
        return SPECIAL[n]
    base = n[3:] if n.startswith("en-") and n.endswith(" of") else n
    label = FORM_ALIASES.get(base, base)
    if label.endswith(" of") or label in ("short for", "only used in"):
        term = (pos[2] if len(pos) > 2 and pos[2] else "") or (pos[1] if len(pos) > 1 else "")
        term = term.lstrip("*")
        gloss = named.get("t") or named.get("gloss") or (pos[3] if len(pos) > 3 and "=" not in pos[3] and label != "inflection of" else "")
        out = label[:1].upper() + label[1:] + (f" {term}" if term else "")
        if gloss:
            out += f" (“{gloss}”)"
        return out
    return ""


def link_sub(m):
    inner = m.group(1)
    if re.match(r"\s*(File|Image|Category|Media)\s*:", inner, re.I):
        return ""
    parts = inner.split("|")
    if len(parts) > 1:
        return parts[-1] or parts[0]
    t = parts[0].lstrip(":")
    t = re.sub(r"^(w|wikipedia|wikt|wiktionary|s|q|c|commons|b)\s*:", "", t, flags=re.I)
    return t.split("#")[0] or t


def preprocess(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<ref\b[^>]*?/>", "", text, flags=re.S | re.I)
    text = re.sub(r"<ref\b[^>]*>.*?</ref>", "", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"<math[^>]*>(.*?)</math>", lambda m: re.sub(r"[{}|]", "", m.group(1)), text, flags=re.S)
    text = text.replace("{{!}}", "\x03").replace("{{=}}", "\x04")
    for _ in range(6):
        new = LINK_RE.sub(link_sub, text)
        if new == text:
            break
        text = new
    text = re.sub(r"\[https?://[^\s\]]+\s+([^\]]+)\]", r"\1", text)
    text = re.sub(r"\[https?://[^\s\]]*\]", "", text)
    return text


def render(text, toks):
    text = preprocess(text)
    for _ in range(40):
        new = TPL_RE.sub(lambda m: handle(m.group(1), toks), text)
        if new == text:
            break
        text = new
    return text


def finish(text):
    text = TOK_RE.sub("", text)
    text = text.replace("{{", "").replace("}}", "")
    text = re.sub(r"</?[A-Za-z][^>]*>", "", text)
    text = html.unescape(text)
    text = text.replace("\x03", "|").replace("\x04", "=").replace("\xa0", " ")
    text = re.sub(r"'{2,}", "", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return text.strip(" ,;:")


def clean(text):
    return finish(render(text, []))


def param_text(value):
    return finish(render(value, [])) if value else ""


# ---------------------------------------------------------------- quotations

CONTAINER_KEYS = ("journal", "newspaper", "magazine", "work", "website", "site", "album", "series")
TITLE_KEYS = ("title", "song", "chapter", "booktitle")
AUTHOR_KEYS = ("author", "authors", "artist", "speaker", "writer", "by", "performer")


def quote_from_token(pos, named):
    lang = pos[0] if pos else named.get("lang", "en")
    if not lang.lower().startswith("en"):
        return None
    passage = named.get("passage") or named.get("text") or named.get("quote") or ""
    t = param_text(passage)
    year = named.get("year") or named.get("date") or ""
    if not year and len(pos) > 1 and re.match(r"^\d{3,4}s?$", pos[1]):
        year = pos[1]
    authors = []
    for k in AUTHOR_KEYS:
        if named.get(k):
            authors.append(named[k])
    if named.get("first") or named.get("last"):
        authors.append((named.get("first", "") + " " + named.get("last", "")).strip())
    for i in range(2, 5):
        for k in ("author", "first", "last"):
            pass
        a = named.get(f"author{i}") or (named.get(f"first{i}", "") + " " + named.get(f"last{i}", "")).strip()
        if a:
            authors.append(a)
    title = next((named[k] for k in TITLE_KEYS if named.get(k)), "")
    container = next((named[k] for k in CONTAINER_KEYS if named.get(k)), "")
    bits = []
    for b in (year, "; ".join(authors) if len(authors) > 1 else (authors[0] if authors else ""), title, container):
        b = re.sub(r"(^|;\s*)(w|wikipedia|s|q|wikt):", r"\1", param_text(b), flags=re.I)
        if b and b not in bits:
            bits.append(b)
    return {"t": t, "src": ", ".join(bits)}


# ---------------------------------------------------------------- pronunciation

ACC_MAP = {"genam": "US", "general american": "US", "ga": "US", "us": "US", "america": "US",
           "rp": "UK", "received pronunciation": "UK", "uk": "UK", "gb": "UK",
           "au": "AU", "aus": "AU", "general australian": "AU", "ca": "CA", "nz": "NZ",
           "ie": "IE", "in": "IN", "za": "ZA"}
FILE_ACC = {"us": "US", "uk": "UK", "gb": "UK", "au": "AU", "ca": "CA", "nz": "NZ",
            "ie": "IE", "in": "IN", "za": "ZA", "sg": "SG"}
AUDIO_FILE_RE = re.compile(r"\.(ogg|oga|opus|wav|mp3|flac|webm)$", re.I)


def norm_accent(items):
    out = []
    for raw in items:
        for a in str(raw).split(","):
            a = a.strip()
            if not a:
                continue
            a = ACC_MAP.get(a.lower(), a)
            if a not in out:
                out.append(a)
    return ", ".join(out)


def parse_pron_line(line, ipa, audio):
    cur = ""
    for m in TPL_RE.finditer(preprocess(line)):
        n, pos, named = split_params(m.group(1))
        if n in ("a", "accent", "i", "qualifier"):
            cur = norm_accent(pos)
        elif n == "ipa":
            if not pos or pos[0] != "en":
                continue
            acc = norm_accent([named["a"]]) if named.get("a") else cur
            for v in pos[1:]:
                v = v.strip()
                if v[:1] in ("/", "[") and {"a": acc, "v": v} not in ipa:
                    ipa.append({"a": acc, "v": v})
        elif n in ("audio", "audio-ipa", "audio-pron"):
            fname = next((p for p in pos if AUDIO_FILE_RE.search(p)), None)
            if not fname:
                continue
            lang = pos[0] if pos and not AUDIO_FILE_RE.search(pos[0]) else "en"
            if lang != "en":
                continue
            fname = re.sub(r"^(File|Image):", "", fname, flags=re.I).strip()
            acc = norm_accent([named["a"]]) if named.get("a") else cur
            if not acc:
                idx = pos.index(next(p for p in pos if AUDIO_FILE_RE.search(p)))
                label = pos[idx + 1] if len(pos) > idx + 1 else ""
                lm = re.search(r"\(([^)]+)\)", label)
                if lm:
                    acc = norm_accent([lm.group(1)])
            if not acc:
                fm = re.match(r"^en-([a-z]{2})(?:-|\.)", fname, re.I)
                if fm:
                    acc = FILE_ACC.get(fm.group(1).lower(), "")
            if not any(x["file"] == fname for x in audio):
                audio.append({"a": acc, "file": fname})


# ---------------------------------------------------------------- section parsing

LANG_H2 = re.compile(r"^==\s*([^=\n]+?)\s*==\s*$", re.M)
HEAD = re.compile(r"^(={3,6})\s*(.+?)\s*\1\s*$")


def english_section(text):
    ms = list(LANG_H2.finditer(text))
    for i, m in enumerate(ms):
        if m.group(1).strip().lower() == "english":
            return text[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(text)]
    return ""


def logical_lines(sec):
    out, buf, n = [], None, 0
    for raw in sec.split("\n"):
        if buf is not None:
            if raw[:1] in ("#", "=") or n > 40:
                out.append(buf)
                buf = None
            else:
                buf += " " + raw
                n += 1
                if buf.count("{{") - buf.count("}}") <= 0:
                    out.append(buf)
                    buf = None
                continue
        if raw.count("{{") - raw.count("}}") > 0:
            buf, n = raw, 0
        else:
            out.append(raw)
    if buf is not None:
        out.append(buf)
    return out


def parse_entry(text):
    entry = {"ipa": [], "audio": [], "pos": []}
    sec = english_section(text)
    if not sec:
        return entry
    cur_pos = None
    in_pos = in_pron = False
    sense = None
    pending = None

    def flush():
        nonlocal pending
        if pending and sense is not None:
            if not pending["t"] and pending.get("plain"):
                s = pending["src"]
                if len(s) > 25 and not re.match(r"^\W*\d{3,4}\b", s):
                    pending = {"t": s, "src": ""}
            if pending["t"]:
                sense["q"].append({"t": pending["t"], "src": pending["src"]})
        pending = None

    for line in logical_lines(sec):
        hm = HEAD.match(line.strip())
        if hm:
            flush()
            name = re.sub(r"\s+\d+$", "", hm.group(2).strip())
            low = name.lower()
            sense = None
            if low == "pronunciation":
                in_pron, in_pos = True, False
            elif low in POS_NAMES:
                in_pron, in_pos = False, True
                cur_pos = {"name": name[:1].upper() + name[1:], "senses": []}
                entry["pos"].append(cur_pos)
            else:
                in_pron = in_pos = False
            continue
        if in_pron:
            parse_pron_line(line, entry["ipa"], entry["audio"])
            continue
        if not in_pos or not line.startswith("#"):
            continue
        m = re.match(r"^(#+)([:*]*)\s*(.*)$", line, re.S)
        marker, rest = m.group(2), m.group(3)
        if marker == "":
            flush()
            d = finish(render(rest, []))
            if not d or d.lower().startswith("redirect"):
                sense = None
                continue
            sense = {"d": d, "ex": [], "q": []}
            cur_pos["senses"].append(sense)
        elif marker == ":" and sense is not None:
            flush()
            toks = []
            text_r = render(rest, toks)
            found = False
            for tok_i in TOK_RE.findall(text_r):
                kind, pos, named = toks[int(tok_i)]
                if kind != "ux":
                    continue
                lang = pos[0] if pos else "en"
                if lang != "en":
                    continue
                sent = pos[1] if len(pos) > 1 else named.get("1", "")
                ex = param_text(sent)
                found = True
                if ex and ex not in sense["ex"]:
                    sense["ex"].append(ex)
            if not found and "{{" not in rest and re.match(r"^\s*'{2,}", rest):
                ex = finish(text_r)
                if len(ex) >= 3 and not re.match(r"^(synonyms?|antonyms?|see)\b", ex, re.I) and ex not in sense["ex"]:
                    sense["ex"].append(ex)
        elif marker == "*" and sense is not None:
            flush()
            toks = []
            text_r = render(rest, toks)
            qs = []
            for tok_i in TOK_RE.findall(text_r):
                kind, pos, named = toks[int(tok_i)]
                if kind == "quote":
                    q = quote_from_token(pos, named)
                    if q:
                        qs.append(q)
            if qs:
                for q in qs[:-1]:
                    if q["t"]:
                        sense["q"].append(q)
                pending = qs[-1]
                if pending["t"]:
                    sense["q"].append(pending)
                    pending = {"t": "", "src": "", "done": True}
            else:
                src = finish(text_r)
                if src:
                    pending = {"t": "", "src": src, "plain": True}
        elif marker == "*:" and sense is not None:
            if pending and not pending["t"] and not pending.get("done"):
                pending["t"] = finish(render(rest, []))
                flush()
    flush()
    return entry


# ---------------------------------------------------------------- dump access

def read_offsets(dump_dir, targets):
    matches, nxt, current = {}, {}, None
    with bz2.open(dump_dir / "en-index.bz2", "rt", encoding="utf-8") as f:
        for line in f:
            try:
                o, _, title = line.rstrip("\n").split(":", 2)
                pos = int(o)
            except ValueError:
                continue
            if current is not None and pos != current:
                nxt[current] = pos
            current = pos
            if title in targets:
                matches[title] = pos
    nxt[current] = (dump_dir / "en-pages.bz2").stat().st_size
    groups = defaultdict(list)
    for w, p in matches.items():
        groups[p].append(w)
    return groups, nxt


def fetch_group(args):
    pages_path, pos, end, names = args
    with open(pages_path, "rb") as f:
        f.seek(pos)
        comp = f.read(end - pos)
    xml = bz2.decompress(comp)
    found = {}
    for m in re.finditer(rb"<page>.*?</page>", xml, re.S):
        try:
            el = ET.fromstring(m.group())
        except ET.ParseError:
            continue
        title = el.findtext("title")
        if title in names:
            found[title] = {
                "text": el.findtext("./revision/text") or "",
                "ts": el.findtext("./revision/timestamp") or "",
            }
    return found


def load_raw(dump_dir, words, cache):
    if cache and Path(cache).exists():
        return json.loads(Path(cache).read_text(encoding="utf-8"))
    targets = set(words) | {w.capitalize() for w in words}
    groups, nxt = read_offsets(dump_dir, targets)
    print("indexed words:", sum(len(v) for v in groups.values()), "streams:", len(groups), flush=True)
    jobs = [(str(dump_dir / "en-pages.bz2"), p, nxt[p], set(n)) for p, n in groups.items()]
    raw = {}
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
        for i, res in enumerate(pool.map(fetch_group, jobs, chunksize=4), 1):
            raw.update(res)
            if i % 100 == 0:
                print("streams", i, "/", len(jobs), flush=True)
    if cache:
        Path(cache).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return raw


# ---------------------------------------------------------------- US-only IPA

US_TOKENS = {"us", "usa", "general american", "ga", "genam"}
US_VARIANTS = {"cot-caught", "non-cot-caught", "mmmm", "nmmm", "æ-tensing", "non-æ-tensing",
               "t-flapping", "non-t-flapping", "cheer-chair", "non-cheer-chair", "ca", "canada"}


def _tokens(label):
    return [t.strip().strip("<>").strip().lower() for t in label.split(",") if t.strip()]


def us_only_ipa(ipa):
    """Keep only US pronunciations: US-labelled, else unlabelled, else US-variant labels.
    Labels are dropped from the result (everything left is US)."""
    for keep in (lambda a: any(t in US_TOKENS for t in _tokens(a)),
                 lambda a: not a.strip(),
                 lambda a: any(t in US_VARIANTS for t in _tokens(a))):
        picked = [i for i in ipa if keep(i["a"])]
        if picked:
            out = []
            for i in picked:
                if not any(o["v"] == i["v"] for o in out):
                    out.append({"a": "", "v": i["v"]})
            return out
    return []


# ---------------------------------------------------------------- main

def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "audio"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump-dir", default=str(DEFAULT_DUMP_DIR))
    ap.add_argument("--raw-cache", default=None, help="optional JSON cache of raw wikitext")
    args = ap.parse_args()
    words = WORDS_FILE.read_text(encoding="utf-8").split()
    raw = load_raw(Path(args.dump_dir), words, args.raw_cache)

    data, manifest, used = {}, {}, set()
    for w in words:
        entry = {"ipa": [], "audio": [], "pos": []}
        for title in (w, w.capitalize()):
            page = raw.get(title)
            if page and english_section(page["text"]):
                entry = parse_entry(page["text"])
                break
        entry["ipa"] = us_only_ipa(entry["ipa"])
        audio = []
        for a in entry["audio"]:
            base = f"{w}-{slug(a['a'])}"
            name, n = f"{base}.m4a", 1
            while name in used:
                n += 1
                name = f"{base}-{n}.m4a"
            used.add(name)
            manifest[name] = {"file": a["file"], "accent": a["a"]}
            audio.append({"a": a["a"] or "Audio", "f": name})
        entry["audio"] = audio
        data[w] = entry

    # merge extra recordings found by discover_audio.py (skip name collisions)
    if EXTRA.exists():
        order = ["US", "UK", "AU", "CA", "NZ", "IN", "IE", "ZA", "SG"]
        rk = lambda l: 100 if l == "Audio" else (order.index(l) if l in order else 50)
        for name, v in json.loads(EXTRA.read_text(encoding="utf-8")).items():
            if name in manifest:
                print("extra name collision, skipped:", name)
                continue
            manifest[name] = {"file": v["file"], "accent": v["accent"]}
            data[v["word"]]["audio"].append({"a": v["accent"], "f": name})
        for e in data.values():
            e["audio"].sort(key=lambda a: (rk(a["a"]), len(a["f"]), a["f"]))

    OUT_JSON.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")

    senses = [s for e in data.values() for p in e["pos"] for s in p["senses"]]
    ts = max((p["ts"] for p in raw.values()), default="")
    print("words:", len(data), "with defs:", sum(bool(e["pos"]) for e in data.values()),
          "senses:", len(senses), "examples:", sum(len(s["ex"]) for s in senses),
          "quotes:", sum(len(s["q"]) for s in senses),
          "words with audio:", sum(bool(e["audio"]) for e in data.values()),
          "audio refs:", len(manifest), "latest revision:", ts)
    print("no entry:", [w for w in words if not data[w]["pos"]])


if __name__ == "__main__":
    main()
