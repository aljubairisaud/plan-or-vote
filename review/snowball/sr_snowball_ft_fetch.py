"""Retrieve full texts for the snowball records sent to full text (screen_snowball.csv decision include/unsure).
Reuses get/pdf_text/view from ../sr_fulltext_fetch.py (imported, unchanged). Order: arXiv PDF (export.arxiv.org mirror, faster here) -> Semantic Scholar
openAccessPdf (by arXiv id or DOI). Writes fulltext/txt/<sid>.txt, fulltext/view/<sid>.txt, fulltext/fetch_log.csv.
Skips sids already done. Usage: python -I sr_snowball_ft_fetch.py"""
import csv
import json
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from sr_fulltext_fetch import UA, get, pdf_text, view  # noqa: E402

FT = HERE / "fulltext"


def s2(pid):
    try:
        return json.loads(get(f"https://api.semanticscholar.org/graph/v1/paper/{pid}?fields=externalIds,openAccessPdf"))
    except Exception:
        return {}


def main():
    (FT / "txt").mkdir(parents=True, exist_ok=True)
    (FT / "view").mkdir(exist_ok=True)
    rows = [r for r in csv.DictReader(open(HERE / "screen_snowball.csv", encoding="utf-8")) if r["decision"] in ("include", "unsure")]
    todo = [r for r in rows if not (FT / "txt" / f"{r['rid_new']}.txt").exists()]
    logp = FT / "fetch_log.csv"
    new = not logp.exists()
    with open(logp, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["sid", "method", "url", "chars", "status"])
        for n, r in enumerate(todo, 1):
            sid, pid = r["rid_new"], r["id"]
            cands = [("arxiv", "https://export.arxiv.org/pdf/" + pid.split(":", 1)[1])] if pid.startswith("arXiv:") else []
            ok = False
            for k in range(2):
                for meth, url in cands:
                    try:
                        t = pdf_text(get(url))
                        if len(t) < 3000:
                            raise ValueError("too short")
                        (FT / "txt" / f"{sid}.txt").write_text(t, encoding="utf-8")
                        (FT / "view" / f"{sid}.txt").write_text(f"{sid} | {r['year']} | {r['title']}\n\n" + view(t), encoding="utf-8")
                        w.writerow([sid, meth, url, len(t), "ok"])
                        ok = True
                        break
                    except Exception as e:
                        w.writerow([sid, meth, url, 0, f"fail: {str(e)[:80]}"])
                if ok or k:
                    break
                p = s2(pid.replace("arXiv:", "ARXIV:"))  # fallback: S2 open-access PDF
                u = (p.get("openAccessPdf") or {}).get("url")
                cands = [("s2_oa", u)] if u else []
                time.sleep(1)
            if not ok and not cands:
                w.writerow([sid, "none", "", 0, "not retrieved"])
            fh.flush()
            print(n, "/", len(todo), sid, "ok" if ok else "MISS", flush=True)
            time.sleep(3)  # arXiv etiquette


if __name__ == "__main__":
    main()
