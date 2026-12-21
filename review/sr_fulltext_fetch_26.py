"""Full-text retrieval for the 26 records excluded by the AI at title/abstract but forwarded by the human re-screen. Same method as sr_fulltext_fetch.py; output in fulltext_check_26/ (txt/ and view/ are not released: copyrighted full texts).
Order: arXiv PDF (arXiv id from the record, or from Semantic Scholar via DOI) -> Semantic Scholar open-access PDF.
Writes fulltext/txt/<rid>.txt (all text), fulltext/view/<rid>.txt (reader view: start of paper + experiment parts),
fulltext/fetch_log.csv. Records with no retrievable text = PRISMA 'reports not retrieved'. Skips rids already done.
Usage: python -I sr_fulltext_fetch.py"""
import csv
import io
import json
import re
import time
import urllib.request
from pathlib import Path

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
FT = HERE / "fulltext_check_26"
UA = {"User-Agent": "sr-search/1.0 (academic literature review)"}
EXP = re.compile(r"(?im)^\s*(\d+(\.\d+)*\.?\s+)?(experiment|evaluation|results|baselines?|setup|ablation|analysis|"
                 r"discussion|comparison|limitations?)s?\b.*$")


def get(url, tries=4):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(5 * 2 ** k)


def pdf_text(b):
    return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(b)).pages)


def view(t, head=7000, budget=16000):
    """Reader view: abstract+intro, then 2.5k-char windows after experiment-like headings, ~16k chars max."""
    out, used = [t[:head]], head
    for m in EXP.finditer(t, head):
        if used >= budget:
            break
        chunk = t[m.start(): m.start() + 2500]
        out.append("\n[...]\n" + chunk)
        used += len(chunk)
    return "".join(out)


def main():
    (FT / "txt").mkdir(parents=True, exist_ok=True)
    (FT / "view").mkdir(exist_ok=True)
    R = {json.loads(l)["rid"]: json.loads(l) for l in open(HERE / "records.jsonl", encoding="utf-8")}
    rids = (FT / "rids.txt").read_text().split()
    todo = [r for r in rids if not (FT / "txt" / f"{r}.txt").exists()]
    ax = lambda r: re.sub(r"v\d+$", "", r.get("arxiv") or (r["id"] if r["source"] == "arxiv" else "")
                          or re.sub(r"(?i)^10\.48550/arxiv\.", "", r.get("doi") or "") * (r.get("doi") or "").lower().startswith("10.48550/"))
    # Semantic Scholar lookup (arXiv id / open-access PDF) for records without an arXiv id
    need = [r for r in todo if not ax(R[r]) and R[r].get("doi")]
    s2 = {}
    for i in range(0, len(need), 400):
        ids = ["DOI:" + R[r]["doi"] for r in need[i:i + 400]]
        req = urllib.request.Request("https://api.semanticscholar.org/graph/v1/paper/batch?fields=externalIds,openAccessPdf",
                                     data=json.dumps({"ids": ids}).encode(), headers={**UA, "Content-Type": "application/json"})
        for k in range(5):
            try:
                res = json.loads(urllib.request.urlopen(req, timeout=120).read())
                break
            except Exception:
                time.sleep(5 * 2 ** k)
        s2.update({r: p or {} for r, p in zip(need[i:i + 400], res)})
    logp = FT / "fetch_log.csv"
    new = not logp.exists()
    with open(logp, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["rid", "method", "url", "chars", "status"])
        for n, rid in enumerate(todo, 1):
            r, p = R[rid], s2.get(rid, {})
            a = ax(r) or (p.get("externalIds") or {}).get("ArXiv", "")
            cands = ([("arxiv", f"https://arxiv.org/pdf/{a}")] if a else []) + \
                    ([("s2_oa", p["openAccessPdf"]["url"])] if (p.get("openAccessPdf") or {}).get("url") else [])
            ok = False
            for meth, url in cands:
                try:
                    t = pdf_text(get(url))
                    if len(t) < 3000:
                        raise ValueError("too short")
                    (FT / "txt" / f"{rid}.txt").write_text(t, encoding="utf-8")
                    (FT / "view" / f"{rid}.txt").write_text(f"{rid} | {r['year']} | {r['title']}\n\n" + view(t), encoding="utf-8")
                    w.writerow([rid, meth, url, len(t), "ok"])
                    ok = True
                    break
                except Exception as e:
                    w.writerow([rid, meth, url, 0, f"fail: {str(e)[:80]}"])
            if not ok and not cands:
                w.writerow([rid, "none", "", 0, "not retrieved"])
            fh.flush()
            print(n, "/", len(todo), rid, "ok" if ok else "MISS", flush=True)
            time.sleep(3)  # arXiv etiquette


if __name__ == "__main__":
    main()
