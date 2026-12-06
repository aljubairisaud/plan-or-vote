"""Write LaTeX parts of the review for the P6 manuscript (week8-p6/latex/):
  sr_prisma.tex   PRISMA 2020 flow diagram (TikZ), numbers read from prisma_counts.json
  sr_appendix.tex longtable of all included studies, numbered S1..Sn (label S:<rid>, cite with \\sref{<rid>})
Usage: python sr_latex.py"""
import csv
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "week8-p6" / "latex"


def esc(s):
    parts = s.split("$")  # keep $...$ math (e.g. P$^{3}$) raw, escape the rest
    rep = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
           "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "$".join(p if i % 2 else "".join(rep.get(ch, ch) for ch in p) for i, p in enumerate(parts)) \
        if s.count("$") % 2 == 0 else "".join(rep.get(ch, ch) for ch in s.replace("$", r"\$"))


def prisma(c):
    idf = c["identified"]
    ta, ft, inc = c["title_abstract_screening"], c["fulltext_ai_readers"], c["included"]
    sought = ta["to_fulltext"]
    retrieved = ft["assessed_by_both"]
    notret = sought - retrieved
    adj = [x for x in csv.DictReader(open(HERE / "fulltext/adjudication/adjudicated.csv", encoding="utf-8"))]
    adj_inc = sum(x["final_decision"].lower() == "include" for x in adj)
    excl_ft = ft["both_exclude"] + (len(adj) - adj_inc) - ft["agreed_exclude_sample"]  # audit sample: all confirmed
    reports = ft["both_include"] + adj_inc
    assert reports - inc["duplicates_at_fulltext"] == inc["included"]
    assert retrieved - excl_ft == reports, (retrieved, excl_ft, reports)
    box = r"\node[draw,rounded corners=2pt,align=left,text width=%s,font=\footnotesize,inner sep=4pt] (%s) at (%s) {%s};"
    L = [r"\begin{figure}[htbp]\centering",
         r"\begin{tikzpicture}[>=stealth]",
         box % ("6.4cm", "id", "0,0", rf"\textbf{{Records identified}} (n = {c['identified_total']:,})\\"
                rf"arXiv n = {idf['arxiv']}; Semantic Scholar n = {idf['semantic_scholar']:,}; IEEE Xplore n = {idf['ieee']}"),
         box % ("5.2cm", "dup", "7.2,0", rf"Duplicates removed (n = {c['duplicates_removed']:,})"),
         box % ("6.4cm", "scr", "0,-1.6", rf"\textbf{{Records screened}} (title/abstract, two AI screeners) (n = {c['unique_records']:,})"),
         box % ("5.2cm", "exs", "7.2,-1.6", rf"Records excluded (n = {ta['excluded_title_abstract']:,})\\"
                + "; ".join(f"{k} n = {v}" for k, v in ta["exclusion_codes"].items())),
         box % ("6.4cm", "sou", "0,-3.2", rf"\textbf{{Reports sought for retrieval}} (n = {sought})"),
         box % ("5.2cm", "nr", "7.2,-3.2", rf"Reports not retrieved (n = {notret})"),
         box % ("6.4cm", "ass", "0,-4.8", rf"\textbf{{Reports assessed for eligibility}} (full text, two AI readers + AI adjudicator) (n = {retrieved})"),
         box % ("5.2cm", "exf", "7.2,-4.8", rf"Reports excluded (n = {excl_ft})\\no planning-strategy comparison, robotics/embodied, not about planning, training only, unusable"),
         box % ("6.4cm", "inc", "0,-7.1", rf"\textbf{{Studies included}} (n = {inc['included']})\\reports n = {reports}; {inc['duplicates_at_fulltext']} second reports of the same study merged\\"
                rf"\textbf{{core set}} (matched compute or reliability, quality $\geq$ {inc['core_rule'].split('>=')[1]}/12) n = {inc['core_set']}"),
         r"\draw[->] (id) -- (scr); \draw[->] (scr) -- (sou); \draw[->] (sou) -- (ass); \draw[->] (ass) -- (inc);",
         r"\draw[->] (id) -- (dup); \draw[->] (scr) -- (exs); \draw[->] (sou) -- (nr); \draw[->] (ass) -- (exf);",
         r"\end{tikzpicture}",
         r"\caption{PRISMA 2020 flow diagram of the systematic review (search 23--24 November 2026). Exclusion codes: "
         r"E1 survey; E2 robotics/embodied or non-LLM planner; E3 training only; E4 no planning-strategy comparison; "
         r"E5 not about planning.}\label{fig:prisma}",
         r"\end{figure}"]
    (OUT / "sr_prisma.tex").write_text("\n".join(L) + "\n", encoding="utf-8")
    return notret, excl_ft, reports


def appendix():
    E = list(csv.DictReader(open(HERE / "evidence_matrix.csv", encoding="utf-8-sig")))
    E.sort(key=lambda e: (-int(e["year"]), e["title"].lower()))
    L = [r"{\footnotesize\setlength{\tabcolsep}{3pt}",
         r"\begin{longtable}{@{}r c p{0.50\linewidth} c c c c p{0.07\linewidth}@{}}",
         r"\caption{All included studies (n = %d). C = compute matched; R = run-to-run reliability measured; "
         r"H = task length/difficulty varied; Q = quality score (0--12); Plan = does structured planning beat direct acting "
         r"in the study's own results; $\star$ = core set. Ordered by year, then title.}\label{tab:included}\\" % len(E),
         r"\toprule ID & Year & Study (arXiv ID or DOI) & C & R & H & Q & Plan \\ \midrule \endfirsthead",
         r"\toprule ID & Year & Study (arXiv ID or DOI) & C & R & H & Q & Plan \\ \midrule \endhead",
         r"\bottomrule \endfoot"]
    for e in E:
        link = re.sub(r"v\d+$", "", e["link"].replace("https://arxiv.org/abs/", "arXiv:").replace("https://doi.org/", "doi:"))
        star = r"$\star$" if e["core"] == "1" else ""
        L.append(rf"\refstepcounter{{study}}\label{{S:{e['rid']}}}S\thestudy{star} & {e['year']} & {esc(e['title'])} "
                 rf"({{\scriptsize {esc(link)}}}) & {e['C']} & {e['R']} & {e['H']} & {e['Qtotal']} & {e['planning_helps']} \\")
    L += [r"\end{longtable}}"]
    (OUT / "sr_appendix.tex").write_text("\n".join(L) + "\n", encoding="utf-8")
    return len(E)


if __name__ == "__main__":
    c = json.loads((HERE / "prisma_counts.json").read_text(encoding="utf-8"))
    print("prisma: not retrieved, excluded at full text, reports =", prisma(c))
    print("appendix rows:", appendix())
