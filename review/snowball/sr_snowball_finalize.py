"""Merge the title/abstract decisions (screen_decisions.txt: rid_new|code|reason, code I/U/E1..E5)
with to_screen.jsonl -> screen_snowball.csv, and write the 'snowball' key into ../prisma_counts.json
(other keys untouched). Usage: python sr_snowball_finalize.py"""
import csv
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PC = HERE.parent / "prisma_counts.json"


def main():
    recs = {json.loads(l)["rid_new"]: json.loads(l) for l in (HERE / "to_screen.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    dec = {}
    for l in (HERE / "screen_decisions.txt").read_text(encoding="utf-8").splitlines():
        if l.strip():
            rid, code, reason = l.split("|", 2)
            dec[rid] = (code, reason)
    assert set(dec) == set(recs), (set(recs) ^ set(dec))
    rows = []
    for rid in sorted(recs):
        code, reason = dec[rid]
        d = {"I": "include", "U": "unsure"}.get(code, "exclude")
        rows.append([rid, recs[rid]["title"], recs[rid]["year"], recs[rid]["id"], d, "I" if d != "exclude" else code, reason])
    with open(HERE / "screen_snowball.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["rid_new", "title", "year", "id", "decision", "code", "reason"])
        w.writerows(rows)
    dc = Counter(r[4] for r in rows)
    ec = Counter(r[5] for r in rows if r[4] == "exclude")
    pool = json.loads((HERE / "pool_counts.json").read_text(encoding="utf-8"))
    known = json.loads((HERE / "known_studies.json").read_text(encoding="utf-8"))
    kr = {}
    for name, hits in known.items():
        if not hits:
            kr[name] = "not in snowball pool"
        else:
            h = hits[0]
            if h["rid_new"]:
                kr[name] = f"recovered ({h['rid_new']}, { {r[0]: r[4] for r in rows}[h['rid_new']]})"
            else:
                miss = [b for b, ok in (("A", h["A"]), ("B", h["B_ta"]), ("C", h["C"])) if not ok]
                kr[name] = f"in pool ({h['n_seeds']} seeds) but failed concept filter (missing block {'+'.join(miss)})"
    snow = {
        "date": "2026-12-04", "rounds": 1, "source": "Semantic Scholar Graph API references+citations",
        "seeds": pool["seeds"], "seeds_resolved": pool["seeds_resolved"],
        "reference_rows": pool["reference_rows"], "citation_rows": pool["citation_rows"],
        "unique_candidates": pool["unique_candidates"], "already_in_records": pool["already_in_records"],
        "new_after_dedup": pool["new_after_dedup"], "new_in_window_2021plus": pool["new_in_window"],
        "pass_concept_filter": pool["pass_concept_filter"],
        "pass_concept_filter_strict_B_in_title": pool["pass_concept_filter_strict_B_in_title"],
        "screened_title_abstract": len(rows), "include": dc["include"], "unsure": dc["unsure"],
        "exclude": dc["exclude"], "to_fulltext": dc["include"] + dc["unsure"],
        "exclusion_codes": dict(sorted(ec.items())), "screener": "single AI screener (Claude Opus)",
        "known_studies_missed_by_db": kr,
    }
    pc = json.loads(PC.read_text(encoding="utf-8"))
    pc["snowball"] = snow
    PC.write_text(json.dumps(pc, indent=2), encoding="utf-8")
    print(json.dumps(snow, indent=2))


if __name__ == "__main__":
    main()
