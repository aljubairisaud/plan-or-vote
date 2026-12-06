"""Merge raw/*.jsonl (all sources) -> records.jsonl with duplicates removed; counts -> prisma_counts.json.
Duplicate = same DOI, same arXiv id, or same normalised title. Keeps the first record, notes all sources.
Usage: python sr_dedupe.py"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent


def norm(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def keys(r):
    ax = re.sub(r"v\d+$", "", r.get("arxiv") or (r["id"] if r["source"] == "arxiv" else ""))
    return [k for k in (("doi", (r.get("doi") or "").lower()), ("ax", ax), ("t", norm(r["title"]))) if k[1]]


def main():
    per, out, seen = {}, [], {}
    # fixed source order so record ids stay stable when sources are added later (screening uses the ids)
    ORDER = ["arxiv", "semantic_scholar", "ieee", "scopus"]
    files = sorted((HERE / "raw").glob("*.jsonl"), key=lambda f: (ORDER.index(f.stem) if f.stem in ORDER else 99, f.stem))
    for f in files:
        recs = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
        per[f.stem] = len(recs)
        for r in recs:
            hit = next((seen[k] for k in keys(r) if k in seen), None)
            if hit is not None:
                out[hit]["found_in"] = sorted(set(out[hit]["found_in"]) | {f.stem})
                if not out[hit].get("abstract") and r.get("abstract"):
                    out[hit]["abstract"] = r["abstract"]
                continue
            r["found_in"] = [f.stem]
            r["rid"] = f"R{len(out) + 1:04d}"
            for k in keys(r):
                seen[k] = len(out)
            out.append(r)
    with open(HERE / "records.jsonl", "w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    c = {"identified": per, "identified_total": sum(per.values()),
         "duplicates_removed": sum(per.values()) - len(out), "unique_records": len(out)}
    pc = HERE / "prisma_counts.json"  # keep later-stage counts (screening etc.)
    pc.write_text(json.dumps({**(json.loads(pc.read_text(encoding="utf-8")) if pc.exists() else {}), **c}, indent=2),
                  encoding="utf-8")
    print(c)


if __name__ == "__main__":
    main()
