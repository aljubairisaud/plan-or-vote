"""analyze_p7.py — metrics for P7 experiments (scorer-v2 stays frozen; it keys on
'condition', P7 records key on 'arm'). Reads the frozen scorer's verdict function only.

Outputs per arm x horizon + overall: pass@1 per-run (vote arms: also per-SAMPLE pass@k
for k=1..5), all-3 (consistency@3 across seeds), any-of-3, answer-agreement@3,
tokens/run, cost, warn histogram. Writes results/v2_p7/metrics_<exp>.json + prints table.
Usage: python analyze_p7.py --experiment p7_s1
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")
from scorer_v2 import canonical, parse_items, score_answer  # noqa: E402

BASE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", required=True)
    ap.add_argument("--manifest", default="tasks_np_calendar_scaled.json")
    args = ap.parse_args()
    man = {t["task_id"]: t for t in json.loads((BASE / args.manifest).read_text(encoding="utf-8"))["tasks"]}
    recs = [json.loads(l) for l in (BASE / "results" / f"experiment_{args.experiment}.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]
    for r in recs:
        r["pass"] = score_answer(r["extracted_answer"], man[r["task_id"]])["pass"]
        r["canon"] = canonical(parse_items(r["extracted_answer"]))

    out = {"experiment": args.experiment, "n_runs": len(recs), "cells": []}
    print(f"experiment {args.experiment}: {len(recs)} runs")
    for arm in sorted({r["arm"] for r in recs}):
        rs = [r for r in recs if r["arm"] == arm]
        by_task = defaultdict(dict)
        for r in rs:
            by_task[r["task_id"]][r["seed"]] = r
        n = len(by_task)
        all3 = sum(all(t["pass"] for t in d.values()) for d in by_task.values()) / n
        any3 = sum(any(t["pass"] for t in d.values()) for d in by_task.values()) / n
        agree = sum(len({t["canon"] for t in d.values()}) == 1 for d in by_task.values()) / n
        per_run = sum(r["pass"] for r in rs) / len(rs)
        tok = sum(r["realized_tokens"] for r in rs) / len(rs)
        cost = sum(r["realized_cost_usd"] for r in rs)
        warns = Counter(w for r in rs for w in r["diag"].get("warns", []))
        row = {"arm": arm, "n_tasks": n, "pass_per_run": round(per_run, 4),
               "consistency_at_3": round(all3, 4), "any_of_3": round(any3, 4),
               "answer_agreement_at_3": round(agree, 4),
               "mean_tokens": round(tok, 1), "cost_usd": round(cost, 4),
               "warns": dict(warns)}
        # per-sample coverage for n-sample arms (vote / rerank candidates)
        samples = [r["diag"].get("vote_samples") or r["diag"].get("candidates") for r in rs]
        if any(samples):
            flat = []
            for r, ss in zip(rs, samples):
                if ss:
                    flat.append([score_answer(s, man[r["task_id"]])["pass"] for s in ss])
            if flat:
                for k in (1, 3, 5):
                    row[f"sample_pass@{k}"] = round(
                        sum(any(c[:k]) for c in flat) / len(flat), 4)
                row["sample_pass_mean"] = round(
                    sum(sum(c) / len(c) for c in flat) / len(flat), 4)
        out["cells"].append(row)
        print(f"  {arm:12s} pass/run {per_run:.3f}  all-3 {all3:.3f}  any-3 {any3:.3f}  "
              f"agree {agree:.3f}  tok {tok:.0f}  ${cost:.3f}  warns {dict(warns)}")

    outdir = BASE / "results" / "v2_p7"
    outdir.mkdir(exist_ok=True)
    (outdir / f"metrics_{args.experiment}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", outdir / f"metrics_{args.experiment}.json")


if __name__ == "__main__":
    main()
