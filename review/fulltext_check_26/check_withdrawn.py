"""Check every included study with an arXiv id for withdrawal (arXiv API comment/summary). Read-only."""
import csv, re, sys, time, urllib.request
from pathlib import Path
H = Path(sys.argv[1])
ids = {}
for f in ["evidence_matrix.csv", "snowball/evidence_matrix_snowball.csv"]:
    p = H / f
    if not p.exists(): continue
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", r.get("link", "") or "")
        if m: ids[m.group(1)] = (r.get("rid") or r.get("sid"), r.get("title", "")[:70])
print(len(ids), "included studies with arXiv ids")
UA = {"User-Agent": "sr-search/1.0 (academic literature review)"}
keys, hits = list(ids), []
for i in range(0, len(keys), 100):
    x = urllib.request.urlopen(urllib.request.Request("http://export.arxiv.org/api/query?max_results=100&id_list=" + ",".join(keys[i:i+100]), headers=UA), timeout=90).read().decode()
    ent = x.split("<entry>")[1:]; seen = globals().setdefault("seen", [0]); seen[0] += len(ent)
    for e in ent:
        aid = re.search(r"<id>http://arxiv.org/abs/([^<v]+)", e).group(1)
        com = (re.search(r"<arxiv:comment[^>]*>([^<]*)", e) or [None, ""])[1]
        summ = re.search(r"<summary>([^<]*)", e).group(1)
        if re.search(r"withdraw", com + " " + summ[:300], re.I):
            hits.append((ids.get(aid), aid, com.strip()[:120]))
    time.sleep(3)
print("entries returned:", seen[0]); print("withdrawn:", len(hits))
for h in hits: print(h)
