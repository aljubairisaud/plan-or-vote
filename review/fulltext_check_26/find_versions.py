"""Look for other (arXiv) versions of records whose publisher full text was not retrieved."""
import json, re, sys, time, urllib.parse, urllib.request
HERE = __import__("pathlib").Path(sys.argv[1])
R = {json.loads(l)["rid"]: json.loads(l) for l in open(HERE / "records.jsonl", encoding="utf-8")}
UA = {"User-Agent": "sr-search/1.0 (academic literature review)"}
norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
for rid in sys.argv[2:]:
    t = R[rid]["title"]
    words = [w for w in norm(t).split() if len(w) > 3][:8]
    q = "+AND+".join("ti:" + urllib.parse.quote(w) for w in words)
    x = urllib.request.urlopen(urllib.request.Request(f"http://export.arxiv.org/api/query?search_query={q}&max_results=5", headers=UA), timeout=60).read().decode()
    hits = re.findall(r"<id>http://arxiv.org/abs/([^<]+)</id>\s*<updated>[^<]*</updated>\s*<published>[^<]*</published>\s*<title>([^<]+)</title>", x)
    best = [(i, ti) for i, ti in hits if norm(ti)[:40] == norm(t)[:40]]
    print(rid, "|", t[:60], "->", best or ("candidates: " + "; ".join(ti.strip()[:50] for _, ti in hits[:2]) if hits else "none"))
    time.sleep(3)
