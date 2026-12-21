"""Convert disk answers (answers/hc2_<name>.json, saved by the round-2 tool) into the export CSV that
`python human_check.py score round2/HUMAN_CHECK2_<name>.csv --round2` reads. Usage: python -I answers_to_csv.py <name>"""
import csv, json, re, sys
from pathlib import Path
H = Path(__file__).resolve().parent
name = sys.argv[1]
d = json.load(open(H / "answers" / ("hc2_" + re.sub(r"\W+", "_", name.strip().lower()) + ".json"), encoding="utf-8"))
OPT = [("include", "I"), ("unsure", "I"), ("exclude", "E1"), ("exclude", "E2"), ("exclude", "E3"), ("exclude", "E4"), ("exclude", "E5")]
rows = list(csv.DictReader(open(H / "HUMAN_CHECK_sheet.csv", encoding="utf-8-sig")))
safe = re.sub(r'\W+', '_', name)
out = H / f"HUMAN_CHECK2_{safe}.csv"
with open(out, "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh)
    w.writerow(["n", "rid", "title", "abstract", "decision (include/exclude/unsure)", "code (I or E1-E5)", "note", "annotator", "time"])
    for r in rows:
        a = d.get(r["rid"]); o = OPT[a["i"]] if a else ("", "")
        w.writerow([r["n"], r["rid"], r["title"], r["abstract"], o[0], o[1], a.get("note", "") if a else "", name, a["t"] if a else ""])
print(out.name, "answered", sum(1 for r in rows if r["rid"] in d), "/", len(rows))
