"""Systematic search (PRISMA 2020) for the merged P6 paper — free sources.
Runs the SAME boolean string on arXiv (API) and Semantic Scholar (bulk search API, covers ACL/NeurIPS/ICLR/...),
window 2021-01-01 .. today, and stores every record with the query, date and source.
  python sr_search.py --count      only print hit counts (pilot)
  python sr_search.py              fetch all records -> raw/<source>.jsonl + search_log.json
Scopus and IEEE Xplore are searched in the browser with the same string (see SEARCH_PROTOCOL.md)."""
import argparse
import datetime as dt
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
UA = {"User-Agent": "sr-search/1.0 (academic literature review)"}

# concept blocks: A = LLM agent, B = planning strategy, C = long/multi-step task, D = empirical comparison
A = ['"large language model"', '"language model agent"', '"LLM agent"', '"LLM-based agent"', "LLM", "LLMs"]
B = ["planning", "planner", '"plan-and-act"', '"plan-then-act"', '"plan-and-execute"', "replanning",
     '"task decomposition"', '"hierarchical planning"']
C = ["agent", "agents", '"long-horizon"', '"multi-step"']
D = ["benchmark", "evaluation", "comparison", "compare", '"empirical study"']
BLOCKS = {"A": A, "B": B, "C": C, "D": D}
# Block D (benchmark/evaluation/comparison) dropped after pilot 23-11: it lost known studies
# (e.g. 'Learning When to Plan'); comparison is judged at screening instead.
# B must appear in the TITLE (pilot 23-11: abstract-only B gave ~7,000 hits, mostly papers that only use a planner)
BT = ["plan", "plans", "planning", "planner", "planners", "replanning", "decomposition"]
TITLE_RE = re.compile(r"\b(" + "|".join(BT) + r")\b", re.I)
Y0, Y1 = 2021, dt.date.today().year


def get(url, tries=6):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read().decode("utf-8")
        except Exception as e:  # 429 / resets: back off
            if k == tries - 1:
                raise
            time.sleep(5 * 2 ** k)
            print("  retry", k + 1, e)


# ---------- arXiv ----------
def arxiv_query():
    o = lambda f, L: "(" + " OR ".join(f"{f}:{t}" for t in L) + ")"
    return " AND ".join([o("abs", A), o("ti", BT), o("abs", C)])


def arxiv(count_only):
    q = arxiv_query()
    base = "http://export.arxiv.org/api/query?search_query=" + urllib.parse.quote(q, safe="")
    xml = get(base + "&max_results=1")
    total = int(re.search(r"totalResults[^>]*>(\d+)<", xml).group(1))
    if count_only:
        return q, total, []
    recs, start = [], 0
    while start < total:
        xml = get(base + f"&start={start}&max_results=500&sortBy=submittedDate&sortOrder=descending")
        ents = re.findall(r"<entry>(.*?)</entry>", xml, re.S)
        if not ents:
            break
        for e in ents:
            f = lambda tag: re.sub(r"\s+", " ", (re.search(rf"<{tag}>(.*?)</{tag}>", e, re.S) or [None, ""])[1]).strip()
            year = int(f("published")[:4] or 0)
            recs.append({"source": "arxiv", "id": f("id").rsplit("/abs/", 1)[-1], "title": f("title"),
                         "abstract": f("summary"), "year": year, "venue": "arXiv",
                         "doi": (re.search(r"<arxiv:doi[^>]*>(.*?)<", e) or [None, ""])[1]})
        start += len(ents)
        time.sleep(3.5)  # arXiv API etiquette
    recs = [r for r in recs if Y0 <= r["year"] <= Y1]
    return q, total, recs


def title_ok(r):
    return bool(TITLE_RE.search(r["title"]))


# ---------- Semantic Scholar ----------
def s2_query():
    return " + ".join("(" + " | ".join(BLOCKS[b]) + ")" for b in "ABC")


def s2(count_only):
    q = s2_query()
    fields = "title,abstract,year,venue,externalIds,publicationTypes"
    base = ("https://api.semanticscholar.org/graph/v1/paper/search/bulk?query=" + urllib.parse.quote(q)
            + f"&year={Y0}-{Y1}&fields={fields}")
    js = json.loads(get(base))
    total = js.get("total", 0)
    if count_only:
        return q, total, []
    recs = []
    while True:
        for p in js.get("data", []):
            ids = p.get("externalIds") or {}
            recs.append({"source": "s2", "id": p.get("paperId"), "title": p.get("title") or "",
                         "abstract": p.get("abstract") or "", "year": p.get("year") or 0,
                         "venue": p.get("venue") or "", "doi": ids.get("DOI", ""), "arxiv": ids.get("ArXiv", ""),
                         "types": p.get("publicationTypes") or []})
        if not js.get("token"):
            break
        time.sleep(1.5)
        js = json.loads(get(base + "&token=" + js["token"]))
    return q, total, recs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", action="store_true")
    a = ap.parse_args()
    RAW.mkdir(exist_ok=True)
    log = {"run_date": dt.date.today().isoformat(), "window": f"{Y0}-{Y1}", "blocks": BLOCKS, "sources": {}}
    for name, fn in (("arxiv", arxiv), ("semantic_scholar", s2)):
        q, total, recs = fn(a.count)
        if name == "semantic_scholar" and not a.count:  # same title rule as the other sources, applied locally
            total_raw, recs = len(recs), [r for r in recs if title_ok(r)]
            q += f"   [then title must match {TITLE_RE.pattern}; {total_raw} fetched before this filter]"
        log["sources"][name] = {"query": q, "reported_total": total, "records_saved": len(recs)}
        print(f"{name}: total={total} saved={len(recs)}")
        if not a.count:
            with open(RAW / f"{name}.jsonl", "w", encoding="utf-8") as fh:
                for r in recs:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    if not a.count:
        (HERE / "search_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        print(json.dumps({k: v["query"] for k, v in log["sources"].items()}, indent=1))
