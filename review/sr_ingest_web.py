"""Ingest records captured from a web database search (IEEE Xplore / Scopus, run in the browser with KFU access).
Input: JSON {query, n, recs:[{title, year, doi, venue, id, abstract}]} (or a tool-result wrapper [{type,text}]).
Writes raw/<source>.jsonl (same schema as sr_search.py) and adds the source to search_log.json.
Usage: python sr_ingest_web.py <capture.json> <source>      e.g.  ... ieee"""
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

src_file, source = Path(sys.argv[1]), sys.argv[2]
js = json.loads(src_file.read_text(encoding="utf-8"))
if isinstance(js, list):  # tool-result wrapper
    js = json.JSONDecoder().raw_decode(js[0]["text"])[0]  # text has a trailer after the JSON
if isinstance(js, str):
    js = json.loads(js)
recs = [{"source": source, "id": str(r.get("id", "")), "title": r["title"], "abstract": r.get("abstract", ""),
         "year": int(r.get("year") or 0), "venue": r.get("venue", ""), "doi": r.get("doi", "")} for r in js["recs"]]
assert len(recs) == js["n"], (len(recs), js["n"])
(HERE / "raw").mkdir(exist_ok=True)
with open(HERE / "raw" / f"{source}.jsonl", "w", encoding="utf-8") as fh:
    for r in recs:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
# keep the capture next to the raw file for the audit trail
(HERE / "raw" / f"{source}_capture.json").write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
log_p = HERE / "search_log.json"
log = json.loads(log_p.read_text(encoding="utf-8"))
log["sources"][source] = {"query": js["query"], "reported_total": js["n"], "records_saved": len(recs),
                          "run_date": dt.date.today().isoformat(), "interface": "web (KFU access), year filter 2021-2026"}
log_p.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
print(source, len(recs), "records,", sum(1 for r in recs if r["abstract"]), "with abstract")
