"""Combine full-text readers A and B -> fulltext/ft_merged.csv, agreement/kappa, and the author's check sheet
fulltext/AUTHOR_CHECK.csv = all papers either reader includes + all disagreements + random 10% of agreed excludes
(seed 29112026). the author fills column author_decision (include/exclude) and author_code. Counts -> prisma_counts.json.
Usage: python sr_ft_merge.py"""
import csv
import json
import random
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
F = HERE / "fulltext"


def read(folder):
    d = {}
    for f in sorted((F / folder).glob("s*.csv")):
        for r in csv.DictReader(f.open(encoding="utf-8")):
            d[r["rid"].strip()] = {k: (v or "").strip() for k, v in r.items()}
    return d


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = Counter(a), Counter(b)
    pe = sum(pa[k] * pb[k] for k in set(a) | set(b)) / n ** 2
    return (po - pe) / (1 - pe) if pe < 1 else 1.0, po


def main():
    A, B = read("A"), read("B")
    R = {json.loads(l)["rid"]: json.loads(l) for l in open(HERE / "records.jsonl", encoding="utf-8")}
    rids = sorted(set(A) & set(B))
    inc = lambda d: d["decision"].lower() == "include"
    rows = []
    for r in rids:
        a, b = A[r], B[r]
        status = "both_include" if inc(a) and inc(b) else "both_exclude" if not (inc(a) or inc(b)) else "disagree"
        rows.append({"rid": r, "status": status, "A": a["decision"], "A_code": a["code"], "B": b["decision"],
                     "B_code": b["code"], "C": a.get("C") or b.get("C"), "R": a.get("R") or b.get("R"),
                     "H": a.get("H") or b.get("H"), "A_note": a.get("note", ""), "B_note": b.get("note", "")})
    with open(F / "ft_merged.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    excl = [x for x in rows if x["status"] == "both_exclude"]
    random.seed(29112026)
    sample = set(x["rid"] for x in random.sample(excl, max(1, round(0.1 * len(excl))))) if excl else set()
    check = [x for x in rows if x["status"] != "both_exclude" or x["rid"] in sample]
    with open(F / "AUTHOR_CHECK.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["rid", "why_checked", "year", "title", "link", "A", "A_code", "A_note", "B", "B_code", "B_note",
                    "author_decision", "author_code"])
        for x in check:
            r = R[x["rid"]]
            ax = r.get("arxiv") or (r["id"] if r["source"] == "arxiv" else "")
            link = f"https://arxiv.org/abs/{ax}" if ax else (f"https://doi.org/{r['doi']}" if r.get("doi") else "")
            why = "10% sample of agreed excludes" if x["status"] == "both_exclude" else x["status"]
            w.writerow([x["rid"], why, r["year"], r["title"], link, x["A"], x["A_code"], x["A_note"], x["B"],
                        x["B_code"], x["B_note"], "", ""])
    k, po = kappa([inc(A[r]) for r in rids], [inc(B[r]) for r in rids])
    st = Counter(x["status"] for x in rows)
    out = {"assessed_by_both": len(rids), "only_A": len(set(A) - set(B)), "only_B": len(set(B) - set(A)),
           **st, "kappa": round(k, 3), "agreement": round(po, 3),
           "exclusion_codes_both_exclude": dict(sorted(Counter(x["A_code"] for x in excl).items())),
           "author_check_rows": len(check), "agreed_exclude_sample": len(sample)}
    pc = HERE / "prisma_counts.json"
    c = json.loads(pc.read_text(encoding="utf-8"))
    c["fulltext_ai_readers"] = out
    pc.write_text(json.dumps(c, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
