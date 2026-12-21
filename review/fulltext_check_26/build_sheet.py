"""Merge the AI-assisted full-text drafts for the 26 records into one decision sheet for the author.
Output: FULLTEXT_CHECK_26.csv (draft decision + evidence; author_decision/author_note filled by the author)."""
import csv, json, sys
from pathlib import Path
H = Path(__file__).resolve().parent
R = {json.loads(l)["rid"]: json.loads(l) for l in open(H.parent / "records.jsonl", encoding="utf-8")}
rids = (H / "rids.txt").read_text().split()
D = {}
for g in "ABC":
    for r in csv.DictReader(open(H / "ai_drafts" / f"draft_group{g}.csv", encoding="utf-8")):
        D[r["rid"]] = r
src = {}
for r in csv.DictReader(open(H / "fetch_log.csv", encoding="utf-8")):
    if r["status"] == "ok":
        src[r["rid"]] = f'{r["method"]}: {r["url"]}'
# R0598: version check done by hand on 21-12-2026 (arXiv abs page v2)
D["R0598"].update(decision="exclude", code="WITHDRAWN",
    evidence="Withdrawn by the authors (arXiv v2, 11 Sep 2025: 'Change the method and experimentation'); no replacement version found. "
             "v1 would meet I1-I5 (iterative per-step planning vs one-shot full plan, Sec 7.3.1 Table 7).", C="", R="", H="")
unavail = {"R0941": "IEEE ICCWAMTIP 2026 (paywalled); abstract: UAV-swarm tactical plans distilled by LoRA fine-tuning",
           "R1081": "Int J Radiat Oncol Biol Phys 2026 (Elsevier, closed); abstract: LLM-guided RL for IMRT treatment planning",
           "R1214": "ITM Web of Conf 2026 (open access, but site blocks automated download); abstract: embodied robot, CLIP ambiguity detection",
           "R1226": "IEEE INFOCOM 2026 (paywalled); abstract: replanning cost pruning for embodied LLM/VLM planners",
           "R1297": "IEEE AIAC 2025 (paywalled); abstract: LLM subgoal planner + RL for household embodied agents"}
link = lambda r: (f"https://arxiv.org/abs/{r['id']}" if r["source"] == "arxiv" else
                  f"https://doi.org/{r['doi']}" if r.get("doi") else f"https://www.semanticscholar.org/paper/{r['id']}")
with open(H / "ai_drafts" / "FULLTEXT_CHECK_26.csv", "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh)
    w.writerow(["rid", "year", "title", "link", "full_text_source", "draft_decision", "draft_code", "borderline",
                "evidence", "where", "C", "R", "H", "author_decision", "author_code", "author_note"])
    for rid in rids:
        r = R[rid]
        if rid in unavail:
            row = ["unavailable", "", "", "Full text not retrieved: " + unavail[rid] + ". Not assessed from the abstract.", "", "", "", ""]
        else:
            d = D[rid]
            ev = d["evidence"]
            b = "yes" if ev.startswith("BORDERLINE:") else ""
            row = [d["decision"], d["code"], b, ev.replace("BORDERLINE: ", ""), d["section"], d["C"], d["R"], d["H"]]
        w.writerow([rid, r.get("year", ""), r["title"].replace("$\\texttt{YC-Bench}$", "YC-Bench").replace("&amp;", "&"), link(r),
                    src.get(rid, "")] + row + ["", "", ""])
print(open(H / "ai_drafts" / "FULLTEXT_CHECK_26.csv", encoding="utf-8-sig").read().count("\n") - 1, "rows")
