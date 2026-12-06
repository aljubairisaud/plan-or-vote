"""One round of backward/forward citation snowballing (reviewer comment A6).
Seeds = the 70 core studies (core_set.csv). For each seed, the Semantic Scholar Graph API (no key) is asked for
/references (backward) and /citations (forward), fields title,abstract,year,externalIds,venue.
Raw responses (all pages) -> snowball/raw/<rid>_<references|citations>.json. Resumable: existing files are skipped.
Polite: >= 1.1 s between requests, exponential back-off on 429/5xx.
Usage: python sr_snowball_fetch.py"""
import csv
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SR = HERE.parent
RAW = HERE / "raw"
UA = {"User-Agent": "sr-search/1.0 (academic literature review)"}
FIELDS = "title,abstract,year,externalIds,venue"
API = "https://api.semanticscholar.org/graph/v1/paper/"
_last = [0.0]


def get(url, tries=8):
    for k in range(tries):
        wait = 1.1 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"error": "404"}
            if k == tries - 1:
                raise
            print("  retry", k + 1, e.code, flush=True)
            time.sleep(min(5 * 2 ** k, 120))
        except Exception as e:
            if k == tries - 1:
                raise
            print("  retry", k + 1, e, flush=True)
            time.sleep(min(5 * 2 ** k, 120))


def seed_id(link):
    m = re.search(r"arxiv\.org/abs/([\d.]+)", link) or re.search(r"arXiv\.([\d.]+)", link, re.I)
    if m:
        return "arXiv:" + m.group(1)
    m = re.search(r"doi\.org/(.+)$", link)
    return "DOI:" + m.group(1)


def seeds():
    with open(SR / "core_set.csv", encoding="utf-8-sig") as fh:
        return [(r["rid"], seed_id(r["link"]), r["title"]) for r in csv.DictReader(fh)]


def fetch(pid, direction):
    pages, off = [], 0
    while True:
        js = get(f"{API}{pid}/{direction}?fields={FIELDS}&limit=1000&offset={off}")
        pages.append(js)
        if "error" in js or js.get("next") is None or not js.get("data"):
            break
        off = js["next"]
        if off >= 9000:  # API offset cap
            break
    return pages


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    for rid, pid, title in seeds():
        for d in ("references", "citations"):
            f = RAW / f"{rid}_{d}.json"
            if f.exists():
                continue
            pages = fetch(pid, d)
            n = sum(len(p.get("data") or []) for p in pages)
            f.write_text(json.dumps({"rid": rid, "s2_id": pid, "title": title, "direction": d,
                                     "fetched": time.strftime("%Y-%m-%d %H:%M"), "pages": pages},
                                    ensure_ascii=False), encoding="utf-8")
            print(rid, pid, d, n, flush=True)


if __name__ == "__main__":
    main()
