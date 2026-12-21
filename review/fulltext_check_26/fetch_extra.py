"""Second attempt: other versions / publisher open-access PDFs for records missed by sr_fulltext_fetch_26.py."""
import csv, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import sr_fulltext_fetch as F
HERE = Path(sys.argv[1]).resolve(); FT = HERE / "fulltext_check_26"
R = {json.loads(l)["rid"]: json.loads(l) for l in open(HERE / "records.jsonl", encoding="utf-8")}
rid, meth, url = sys.argv[2:5]
try:
    t = F.pdf_text(F.get(url, tries=2))
    assert len(t) > 3000, "too short"
    (FT / "txt" / f"{rid}.txt").write_text(t, encoding="utf-8")
    (FT / "view" / f"{rid}.txt").write_text(f"{rid} | {R[rid]['year']} | {R[rid]['title']}\n\n" + F.view(t), encoding="utf-8")
    st, n = "ok", len(t)
except Exception as e:
    st, n = f"fail: {str(e)[:80]}", 0
with open(FT / "fetch_log.csv", "a", newline="", encoding="utf-8") as fh:
    csv.writer(fh).writerow([rid, meth, url, n, st])
print(rid, st, n)
