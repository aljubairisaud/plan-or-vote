"""Recompute the review statistics quoted in the paper from the evidence matrices.
Usage: python -I review_stats.py [--with-ft26]   (--with-ft26 adds fulltext_26/evidence_matrix_ft26.csv)"""
import csv, sys
from collections import Counter
from pathlib import Path
HERE = Path(__file__).resolve().parent
H = HERE.parent
files = [H / "evidence_matrix.csv", H / "snowball" / "evidence_matrix_snowball.csv"]
if "--with-ft26" in sys.argv:
    files.append(HERE / "evidence_matrix_ft26.csv")
rows = [r for f in files for r in csv.DictReader(open(f, encoding="utf-8-sig"))]
n = len(rows); q = lambda k: [int(r[k]) for r in rows]
print("included", n, {f.name: sum(1 for _ in csv.DictReader(open(f, encoding="utf-8-sig"))) for f in files})
print("planning_helps", dict(Counter(r["planning_helps"] for r in rows)))
print("core", sum(r["core"] == "1" for r in rows), "| C", sum(r["C"] == "1" for r in rows), "R", sum(r["R"] == "1" for r in rows), "H", sum(r["H"] == "1" for r in rows))
print("Q2=2:", q("Q2").count(2), "| Q2=2 & Q3=2:", sum(int(r["Q2"]) == 2 and int(r["Q3"]) == 2 for r in rows),
      "| Q5=0:", q("Q5").count(0), "| Q3>=1:", sum(x >= 1 for x in q("Q3")))
for k in ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"]:
    v = q(k); print(f"{k} mean {sum(v)/n:.2f}  scored2 {v.count(2)}  scored0 {v.count(0)}")
