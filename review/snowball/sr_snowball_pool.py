"""Build the snowball candidate pool from snowball/raw/*.json (output of sr_snowball_fetch.py).
Steps (counts -> snowball/pool_counts.json):
  1. all reference / citation rows over the 70 seeds
  2. deduplicate among themselves (arXiv id, DOI, normalised title; same keys as sr_dedupe.py)
  3. remove candidates already in records.jsonl (database search) -> new records
  4. window: year >= 2021 (SEARCH_PROTOCOL.md: 1 Jan 2021 - search date); missing year -> inferred from arXiv id
  5. concept filter = same blocks as the database search, A AND B AND C on title+abstract
     (also reported: strict variant with B in title only, as in the database search)
Outputs: candidates.csv (all new records with flags), to_screen.jsonl (records passing step 5, rid_new S0001..),
known_studies.json (trace of the 6 known studies missed by the database search).
Usage: python sr_snowball_pool.py"""
import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SR = HERE.parent
Y0 = 2021

A_RE = re.compile(r"large language models?|language model agents?|\bLLM[- ]?agents?\b|\bLLM-based agents?\b|\bLLMs?\b", re.I)
B_RE = re.compile(r"\b(plan|plans|planning|planner|planners|replanning|decomposition)\b", re.I)
C_RE = re.compile(r"\bagents?\b|long[- ]horizon|multi[- ]step", re.I)

KNOWN = {  # the 6 known studies the database search missed (recall 11/17)
    "NATURAL PLAN": ("2406.04520", r"natural plan"),
    "To CoT or not to CoT": ("2409.12183", r"to cot or not to cot"),
    "AgencyBench": ("", r"agencybench"),
    "ReAct": ("2210.03629", r"^react: synergizing reasoning and acting"),
    "ReflAct": ("", r"^reflact"),
    "tau-bench": ("2406.12045", r"(tau|τ)-?bench"),
}


def norm(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def keys(doi, ax, title):
    ax = re.sub(r"v\d+$", "", ax or "")
    return [k for k in (("doi", (doi or "").lower()), ("ax", ax), ("t", norm(title))) if k[1]]


def rec_keys(r):
    return keys(r.get("doi"), r.get("arxiv") or (r["id"] if r["source"] == "arxiv" else ""), r["title"])


def year_of(p):
    if p.get("year"):
        return int(p["year"])
    ax = (p.get("externalIds") or {}).get("ArXiv") or ""
    m = re.match(r"(\d\d)(\d\d)\.", ax)
    return 2000 + int(m.group(1)) if m else None


def main():
    db = set()
    for l in (SR / "records.jsonl").read_text(encoding="utf-8").splitlines():
        if l.strip():
            db.update(rec_keys(json.loads(l)))

    rows = {"references": 0, "citations": 0}
    seeds_ok, seeds_404 = 0, []
    pool, seen = [], {}
    for f in sorted((HERE / "raw").glob("*.json")):
        js = json.loads(f.read_text(encoding="utf-8"))
        d, rid = js["direction"], js["rid"]
        if any("error" in p for p in js["pages"]):
            seeds_404.append(f"{rid}:{d}")
            continue
        if d == "references":
            seeds_ok += 1
        side = "citedPaper" if d == "references" else "citingPaper"
        for pg in js["pages"]:
            for row in pg.get("data") or []:
                p = row.get(side) or {}
                if not p.get("title"):
                    continue
                rows[d] += 1
                ids = p.get("externalIds") or {}
                ks = keys(ids.get("DOI"), ids.get("ArXiv"), p["title"])
                hit = next((seen[k] for k in ks if k in seen), None)
                if hit is not None:
                    c = pool[hit]
                    c["via"].add(f"{rid}:{'B' if d == 'references' else 'F'}")
                    if not c["abstract"] and p.get("abstract"):
                        c["abstract"] = p["abstract"]
                    continue
                c = {"title": p["title"].strip(), "abstract": (p.get("abstract") or "").strip(), "year": year_of(p),
                     "venue": p.get("venue") or "", "arxiv": ids.get("ArXiv") or "", "doi": ids.get("DOI") or "",
                     "s2": p.get("paperId") or "", "keys": ks, "via": {f"{rid}:{'B' if d == 'references' else 'F'}"}}
                for k in ks:
                    seen[k] = len(pool)
                pool.append(c)

    for c in pool:
        c["in_db"] = any(k in db for k in c["keys"])
        c["in_window"] = c["year"] is not None and c["year"] >= Y0
        ta = c["title"] + " " + c["abstract"]
        c["A"], c["B_ta"], c["B_ti"], c["C"] = (bool(A_RE.search(ta)), bool(B_RE.search(ta)),
                                                bool(B_RE.search(c["title"])), bool(C_RE.search(ta)))
        c["concept"] = c["A"] and c["B_ta"] and c["C"]
        c["concept_strict"] = c["A"] and c["B_ti"] and c["C"]

    new = [c for c in pool if not c["in_db"]]
    win = [c for c in new if c["in_window"]]
    passing = [c for c in win if c["concept"]]
    for i, c in enumerate(passing, 1):
        c["rid_new"] = f"S{i:04d}"
    counts = {
        "seeds": 70, "seeds_resolved": seeds_ok, "seed_lookups_not_found": seeds_404,
        "reference_rows": rows["references"], "citation_rows": rows["citations"],
        "rows_total": rows["references"] + rows["citations"],
        "unique_candidates": len(pool),
        "already_in_records": len(pool) - len(new), "new_after_dedup": len(new),
        "no_year": sum(c["year"] is None for c in new),
        "new_in_window": len(win),
        "in_window_missing_abstract": sum(not c["abstract"] for c in win),
        "pass_concept_filter": len(passing),
        "pass_concept_filter_strict_B_in_title": sum(c["concept_strict"] for c in win),
    }
    (HERE / "pool_counts.json").write_text(json.dumps(counts, indent=2), encoding="utf-8")

    with open(HERE / "candidates.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["rid_new", "title", "year", "arxiv", "doi", "s2", "in_window", "A", "B_ta", "B_ti", "C",
                    "concept", "has_abstract", "via"])
        for c in new:
            w.writerow([c.get("rid_new", ""), c["title"], c["year"], c["arxiv"], c["doi"], c["s2"], int(c["in_window"]),
                        int(c["A"]), int(c["B_ta"]), int(c["B_ti"]), int(c["C"]), int(c["concept"]),
                        int(bool(c["abstract"])), ";".join(sorted(c["via"]))])
    with open(HERE / "to_screen.jsonl", "w", encoding="utf-8") as fh:
        for c in passing:
            fh.write(json.dumps({"rid_new": c["rid_new"], "title": c["title"], "year": c["year"],
                                 "id": ("arXiv:" + c["arxiv"]) if c["arxiv"] else ("DOI:" + c["doi"]) if c["doi"] else "S2:" + c["s2"],
                                 "abstract": c["abstract"], "via": sorted(c["via"])}, ensure_ascii=False) + "\n")

    known = {}
    for name, (ax, pat) in KNOWN.items():
        hits = [c for c in pool if (ax and c["arxiv"] == ax) or re.search(pat, c["title"], re.I)]
        known[name] = [{"title": c["title"], "arxiv": c["arxiv"], "year": c["year"], "in_db": c["in_db"],
                        "in_window": c["in_window"], "concept": c["concept"], "concept_strict": c["concept_strict"],
                        "A": c["A"], "B_ta": c["B_ta"], "C": c["C"], "has_abstract": bool(c["abstract"]),
                        "rid_new": c.get("rid_new", ""), "n_seeds": len(c["via"]), "via": sorted(c["via"])}
                       for c in hits]
    (HERE / "known_studies.json").write_text(json.dumps(known, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(counts, indent=2))
    for k, v in known.items():
        print(k, [(h["title"][:50], h["in_db"], h["in_window"], h["concept"], h["rid_new"], h["n_seeds"]) for h in v])


if __name__ == "__main__":
    main()
