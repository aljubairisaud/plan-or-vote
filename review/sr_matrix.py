"""Build the evidence matrix and the core set from full-text decisions + quality/extraction.
Included = both readers include, or adjudicator include; minus duplicates found at full text (DUP_FT).
Core set rule (fixed 30 Nov 2026, before any synthesis by strategy):
  (matched compute: C flag or Q2 == 2) OR (reliability: R flag or Q3 == 2)  AND  quality total Q1..Q6 >= 6 (of 12).
Writes evidence_matrix.csv, core_set.csv, counts -> prisma_counts.json["included"].
Usage: python sr_matrix.py"""
import csv
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DUP_FT = {"R1203": "R0625", "R1158": "R0625", "R0968": "R0787", "R0896": "R0829", "R1277": "R0158",
          "R1372": "R0164", "R1136": "R0433", "R1017": "R0542", "R1058": "R0838"}
# ^ same study, second report (renamed arXiv version / journal version), found by full-text similarity at extraction;
#   PRISMA counts reports vs studies; the first-retrieved report is kept as the study record.
QMIN = 6


def main():
    R = {json.loads(l)["rid"]: json.loads(l) for l in open(HERE / "records.jsonl", encoding="utf-8")}
    ft = {x["rid"]: x for x in csv.DictReader(open(HERE / "fulltext/ft_merged.csv", encoding="utf-8"))}
    adj = {x["rid"]: x for x in csv.DictReader(open(HERE / "fulltext/adjudication/adjudicated.csv", encoding="utf-8"))}
    q = {}
    for f in sorted((HERE / "quality/out").glob("q*.csv")):
        for x in csv.DictReader(open(f, encoding="utf-8")):
            q[x["rid"].strip()] = x
    flags = {r: (x["C"], x["R"], x["H"]) for r, x in ft.items() if x["status"] == "both_include"}
    flags.update({r: (x["C"], x["R"], x["H"]) for r, x in adj.items() if x["final_decision"].lower() == "include"})
    inc = sorted(r for r in flags if r not in DUP_FT)
    missing = [r for r in inc if r not in q]
    assert not missing, f"no quality row for {missing}"
    rows = []
    for r in inc:
        x, (C, Rf, H) = q[r], flags[r]
        qs = [int(x[f"Q{i}"] or 0) for i in range(1, 7)]
        rec = R[r]
        ax = rec.get("arxiv") or (rec["id"] if rec["source"] == "arxiv" else "")
        matched = C == "1" or qs[1] == 2
        reliab = Rf == "1" or qs[2] == 2
        rows.append({"rid": r, "year": rec["year"], "title": rec["title"],
                     "link": f"https://arxiv.org/abs/{ax}" if ax else (f"https://doi.org/{rec['doi']}" if rec.get("doi") else ""),
                     "via": "adjudicator" if r in adj else "both_readers",
                     "C": int(matched), "R": int(reliab), "H": int(H == "1" or qs[3] == 2),
                     **{f"Q{i}": qs[i - 1] for i in range(1, 7)}, "Qtotal": sum(qs),
                     "core": int((matched or reliab) and sum(qs) >= QMIN),
                     **{k: x[k] for k in ("strategies", "models", "benchmark", "metric", "finding", "planning_helps", "condition")}})
    for name, data in (("evidence_matrix.csv", rows), ("core_set.csv", [r for r in rows if r["core"]])):
        with open(HERE / name, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(data)
    core = [r for r in rows if r["core"]]
    out = {"included": len(rows), "duplicates_at_fulltext": len(DUP_FT), "core_set": len(core), "core_rule": f"(C or R) and Qtotal>={QMIN}",
           "C": sum(r["C"] for r in rows), "R": sum(r["R"] for r in rows), "H": sum(r["H"] for r in rows),
           "Q_means": {f"Q{i}": round(sum(r[f'Q{i}'] for r in rows) / len(rows), 2) for i in range(1, 7)},
           "planning_helps_all": dict(Counter(r["planning_helps"].lower() for r in rows)),
           "planning_helps_core": dict(Counter(r["planning_helps"].lower() for r in core)),
           "year": dict(sorted(Counter(r["year"] for r in rows).items()))}
    pc = HERE / "prisma_counts.json"
    c = json.loads(pc.read_text(encoding="utf-8"))
    c["included"] = out
    pc.write_text(json.dumps(c, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
