"""Combine screener A and B title/abstract decisions.
-> screening/merged.csv (rid, A, B, to_fulltext), Cohen's kappa (include-or-unsure vs exclude),
   exclusion reasons (both screeners exclude: A's code), counts into prisma_counts.json.
Usage: python sr_screen_merge.py"""
import csv
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
S = HERE / "screening"


def read(folder):
    d = {}
    for f in sorted((S / folder).glob("batch*.csv")):
        for r in csv.DictReader(f.open(encoding="utf-8")):
            d[r["rid"].strip()] = (r["decision"].strip().lower(), r["code"].strip())
    return d


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = Counter(a), Counter(b)
    pe = sum(pa[k] * pb[k] for k in set(a) | set(b)) / n ** 2
    return (po - pe) / (1 - pe) if pe < 1 else 1.0, po


def main():
    A, B = read("A"), read("B")
    rids = sorted(set(A) & set(B))
    keep = lambda d: d[0] != "exclude"
    rows, reasons = [], Counter()
    for r in rids:
        fwd = keep(A[r]) or keep(B[r])  # either screener says include/unsure -> full text
        rows.append({"rid": r, "A": A[r][0], "B": B[r][0], "to_fulltext": int(fwd)})
        if not fwd:
            reasons[A[r][1]] += 1
    with open(S / "merged.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["rid", "A", "B", "to_fulltext"])
        w.writeheader()
        w.writerows(rows)
    k, po = kappa([keep(A[r]) for r in rids], [keep(B[r]) for r in rids])
    k3, po3 = kappa([A[r][0] for r in rids], [B[r][0] for r in rids])
    out = {"screened_by_both": len(rids), "only_A": len(set(A) - set(B)), "only_B": len(set(B) - set(A)),
           "to_fulltext": sum(r["to_fulltext"] for r in rows), "excluded_title_abstract": sum(reasons.values()),
           "exclusion_codes": dict(sorted(reasons.items())),
           "kappa_keep_vs_exclude": round(k, 3), "agreement_keep_vs_exclude": round(po, 3),
           "kappa_3way": round(k3, 3), "agreement_3way": round(po3, 3)}
    pc = HERE / "prisma_counts.json"
    c = json.loads(pc.read_text(encoding="utf-8")) if pc.exists() else {}
    c["title_abstract_screening"] = out
    pc.write_text(json.dumps(c, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
