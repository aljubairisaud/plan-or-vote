"""Completed full-text worksheet (one row per record: decision + evidence).
Writes Saud_Full_Text_Check_26_completed.html; print to PDF with Edge headless (see run line at the bottom)."""
import csv, html
from pathlib import Path
H = Path(__file__).resolve().parent
rows = list(csv.DictReader(open(H / "FULLTEXT_CHECK_26_FINAL.csv", encoding="utf-8-sig")))
e = html.escape
lab = lambda r: ("INCLUDE" if r["decision"] == "include" else "UNAVAILABLE" if r["decision"] == "unavailable"
                 else "EXCLUDE – WITHDRAWN" if r["code"] == "WITHDRAWN" else f"EXCLUDE {r['code']}")
col = lambda r: "#0b6b50" if r["decision"] == "include" else "#5a6470" if r["decision"] == "unavailable" else "#9b2c2c"
trs = "".join(f"""<tr><td class=id><a href="{e(r['link'])}">{r['rid']}</a></td><td>{e(r['title'])}<div class=y>{r['year']}</div></td>
<td><b style="color:{col(r)}">{lab(r)}</b>{' · C='+r['C']+' R='+r['R']+' H='+r['H'] if r['decision']=='include' else ''}<br>{e(r['justification'][:1].upper()+r['justification'][1:])}
{('<br><i>Where: '+e(r['where'])+'</i>') if r['where'] and r['decision']!='unavailable' else ''}</td></tr>""" for r in rows)
n = lambda f: sum(1 for r in rows if f(r))
summ = (f"Included {n(lambda r: r['decision']=='include')} · Excluded {n(lambda r: r['decision']=='exclude' and r['code']!='WITHDRAWN')} "
        f"(E1 1; E2 2; E3 1; E4 9; E5 3) · Withdrawn {n(lambda r: r['code']=='WITHDRAWN')} · Not retrieved {n(lambda r: r['decision']=='unavailable')}")
doc = f"""<!doctype html><html><head><meta charset=utf-8><style>
@page{{size:A4;margin:14mm 12mm}} body{{font:9.6pt/1.38 "Segoe UI",Arial,sans-serif;color:#1b2733}}
.top{{border-top:6px solid #0e6b62;padding-top:6px;color:#0e6b62;font-weight:700;font-size:9pt;letter-spacing:.04em}}
h1{{font-size:20pt;margin:4px 0 2px;color:#16303f}} p{{margin:4px 0}}
table{{border-collapse:collapse;width:100%;margin-top:8px}} th{{background:#16303f;color:#fff;text-align:left;padding:5px 7px;font-size:8.5pt}}
td{{padding:6px 7px;vertical-align:top;border-bottom:1px solid #d9dee3}} tr:nth-child(even) td{{background:#f3f6f8}}
td.id{{width:52px;font-weight:700}} td.id a{{color:#0e6b62;text-decoration:none}} td:nth-child(2){{width:34%}} .y{{color:#6b7680;font-size:8pt}}
tr{{page-break-inside:avoid}} .sum{{background:#eef5f3;border-left:4px solid #0e6b62;padding:6px 9px;margin:8px 0}}
.foot{{color:#6b7680;font-size:8pt;margin-top:10px}}</style></head><body>
<div class=top>PLAN OR VOTE / AUTHOR WORKSHEET — COMPLETED</div>
<h1>Full-text decisions: 26 records</h1>
<p>Records excluded by the AI at title/abstract and forwarded by the human re-screen. Each record was assessed in full text against the
original full-text criteria (Appendix B: I1–I5; E1–E6). Other versions were checked (arXiv versions, CEUR/MDPI publisher copies).
Evidence quotes were located in the full text; the author made each decision.</p>
<div class=sum><b>Result:</b> {summ}. Assessed 21 of 26 (21 full texts retrieved). The original blinded screening decisions and
agreement statistics (κ = 0.12) are unchanged.</div>
<table><tr><th>LINK</th><th>RECORD TITLE</th><th>DECISION AND EVIDENCE</th></tr>{trs}</table>
<p class=foot>Source: aljubairisaud/plan-or-vote, review/fulltext_check_26/FULLTEXT_CHECK_26_FINAL.csv · 21 December 2026 · Saud Aljubairi</p>
</body></html>"""
(H / "Saud_Full_Text_Check_26_completed.html").write_text(doc, encoding="utf-8")
print("html ok")
