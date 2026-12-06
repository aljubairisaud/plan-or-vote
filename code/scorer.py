"""scorer.py — deterministic scorer and metric calculator for the P4 MVE.

Loads results/experiment_<id>.jsonl (one record per run), evaluates each
run's extracted answer against the FROZEN per-task checklist (exact
substring / regex checks -- no LLM judge), and writes:

  scored_results.json  every run with per-check detail + pass flag
  metrics_summary.json cell/condition metrics, floor-check gate report,
                       spend comparison (matched ceiling vs realized spend)

Definitions (frozen)
  pass@1_any   : fraction of tasks in a cell solved in AT LEAST ONE of the
                 3 runs  ("did the condition ever solve it")
  pass@1_mean  : mean over task-runs of the per-run pass indicator
                 ("average solve rate per attempt")
  consistency@3: fraction of tasks where all 3 runs have the SAME pass
                 outcome AND the same normalized final answer

Usage
  .venv python scorer.py --experiment <experiment_id|jsonl path> [--out-dir results]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

SCORER_VERSION = "scorer-v1-frozen-2026-10-03"
FLOOR_GATE_THRESHOLD = 0.05  # predeclared Week-4 gate (<=5% = floor)
SOLUTION_MARKER = "SOLUTION:"

CONDITION_ORDER = ["direct", "plan_then_act", "direct_spend_matched"]
CONDITION_LABEL = {
    "direct": "A Direct (baseline)",
    "plan_then_act": "B Plan-then-act",
    "direct_spend_matched": "E Direct spend-matched (diagnostic control)",
}


def norm(s: str) -> str:
    return " ".join((s or "").split()).lower()


def extract_solution(text: str) -> str:
    if SOLUTION_MARKER in text:
        return text.rsplit(SOLUTION_MARKER, 1)[1].strip()
    return ""


def evaluate_checklist(answer: str, checklist: list[dict]) -> list[dict]:
    a = norm(answer)
    results = []
    for c in checklist:
        ctype, pattern = c["type"], c["pattern"]
        if ctype == "contains":
            ok = pattern.lower() in a
        elif ctype == "not_contains":
            ok = pattern.lower() not in a
        elif ctype == "regex":
            ok = re.search(pattern, answer or "", re.IGNORECASE | re.DOTALL) is not None
        else:
            ok = False
        results.append(
            {
                "check_id": c["id"],
                "description": c.get("description", ""),
                "type": ctype,
                "pattern": pattern,
                "pass": bool(ok),
            }
        )
    return results


def manipulation_compliant(record: dict) -> bool | None:
    """True when a plan_then_act run actually produced a numbered plan first."""
    if record["condition"] != "plan_then_act":
        return None
    calls = record.get("calls", [])
    if len(calls) < 2:
        return False
    return re.search(r"\b1[\).]\s", calls[0].get("output", "")) is not None


def load_jsonl(path: Path) -> list[dict]:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def cell_metrics(runs_by_task: dict) -> dict:
    """runs_by_task: task_id -> list of scored run dicts (one condition/cell)."""
    n_tasks = len(runs_by_task)
    if n_tasks == 0:
        return {"n_tasks": 0}
    any_pass, mean_pass, consistent, all_pass = 0, 0.0, 0, 0
    for runs in runs_by_task.values():
        flags = [r["pass"] for r in runs]
        answers = {norm(r["extracted_answer"]) for r in runs}
        any_pass += int(any(flags))
        all_pass += int(all(flags))
        mean_pass += sum(flags) / len(flags)
        if len(flags) >= 2 and len(set(flags)) == 1 and len(answers) == 1:
            consistent += 1
    return {
        "n_tasks": n_tasks,
        "n_runs": sum(len(r) for r in runs_by_task.values()),
        "pass_at_1_any": round(any_pass / n_tasks, 4),
        "pass_at_1_mean": round(mean_pass / n_tasks, 4),
        "all_runs_pass_rate": round(all_pass / n_tasks, 4),
        "consistency_at_3": round(consistent / n_tasks, 4),
        "mean_realized_tokens": round(
            sum(r["realized_tokens"] for r in runs_by_task.values() for r in r)
            / max(1, sum(len(r) for r in runs_by_task.values())),
            1,
        ),
        "mean_realized_cost_usd": round(
            sum(r["realized_cost_usd"] for r in runs_by_task.values() for r in r)
            / max(1, sum(len(r) for r in runs_by_task.values())),
            8,
        ),
        "budget_exhaustion_rate": round(
            sum(int(r["budget_exhausted"]) for r in runs_by_task.values() for r in r)
            / max(1, sum(len(r) for r in runs_by_task.values())),
            4,
        ),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="P4 MVE scorer (frozen)")
    ap.add_argument("--experiment", required=True,
                    help="experiment id or path to experiment_<id>.jsonl")
    ap.add_argument("--manifest", default="tasks_calendar.json")
    ap.add_argument("--out-dir", default=str(BASE_DIR / "results"))
    args = ap.parse_args(argv)

    p = Path(args.experiment)
    jsonl_path = p if p.suffix == ".jsonl" and p.exists() else (
        BASE_DIR / "results" / f"experiment_{args.experiment}.jsonl"
    )
    if not jsonl_path.exists():
        print(f"No results file found for experiment: {args.experiment} "
              f"(looked for {jsonl_path})")
        return 1
    manifest = json.loads((BASE_DIR / args.manifest).read_text(encoding="utf-8"))
    tasks = {t["task_id"]: t for t in manifest["tasks"]}
    records = load_jsonl(jsonl_path)

    # ---- score every run -------------------------------------------------
    scored = []
    for r in records:
        task = tasks[r["task_id"]]
        answer = r.get("extracted_answer") or extract_solution(r.get("raw_output", ""))
        checks = evaluate_checklist(answer, task["evaluation_checklist"])
        scored.append(
            {
                "experiment_id": r["experiment_id"],
                "task_id": r["task_id"],
                "family": r["family"],
                "horizon": r["horizon"],
                "floor_check_gate_task": r.get("floor_check_gate_task", False),
                "condition": r["condition"],
                "seed": r["seed"],
                "extracted_answer": answer,
                "checks": checks,
                "checks_passed": sum(c["pass"] for c in checks),
                "checks_total": len(checks),
                "pass": all(c["pass"] for c in checks) and bool(checks),
                "budget_exhausted": r.get("budget_exhausted", False),
                "realized_tokens": r.get("realized_tokens", 0),
                "ceiling_tokens": r.get("ceiling_tokens"),
                "realized_cost_usd": r.get("realized_cost_usd", 0.0),
                "n_calls": r.get("n_calls", 0),
                "manipulation_compliant": manipulation_compliant(r),
                "prompt_version": r.get("prompt_version"),
                "mode": r.get("mode"),
                "timestamp": r.get("timestamp"),
            }
        )

    # ---- group into cells ------------------------------------------------
    cell_runs = defaultdict(lambda: defaultdict(list))   # (cond, fam, hor) -> task -> runs
    cond_runs = defaultdict(lambda: defaultdict(list))   # cond -> task -> runs
    for s in scored:
        cell_runs[(s["condition"], s["family"], s["horizon"])][s["task_id"]].append(s)
        cond_runs[s["condition"]][s["task_id"]].append(s)

    cells = []
    for (cond, fam, hor), by_task in sorted(cell_runs.items()):
        m = cell_metrics(by_task)
        ceiling = next(
            (s["ceiling_tokens"] for s in scored
             if s["condition"] == cond and s["family"] == fam and s["horizon"] == hor),
            None,
        )
        cells.append(
            {
                "condition": cond,
                "condition_label": CONDITION_LABEL.get(cond, cond),
                "family": fam,
                "horizon": hor,
                "ceiling_tokens": ceiling,
                "matched_ceiling_vs_realized": {
                    "ceiling_tokens": ceiling,
                    "mean_realized_tokens": m.get("mean_realized_tokens"),
                    "mean_realization_ratio": round(
                        (m.get("mean_realized_tokens", 0) or 0) / (ceiling or 1), 4
                    ),
                },
                **m,
            }
        )

    by_condition = []
    for cond in CONDITION_ORDER:
        if cond in cond_runs:
            m = cell_metrics(cond_runs[cond])
            comp = [s["manipulation_compliant"] for s in scored
                    if s["condition"] == cond and s["manipulation_compliant"] is not None]
            by_condition.append(
                {
                    "condition": cond,
                    "condition_label": CONDITION_LABEL.get(cond, cond),
                    **m,
                    "manipulation_compliance_rate": round(
                        sum(comp) / len(comp), 4) if comp else None,
                    "total_realized_cost_usd": round(
                        sum(s["realized_cost_usd"] for s in scored
                            if s["condition"] == cond), 6),
                }
            )

    # ---- floor-check gate (Week-4 required action 3) ----------------------
    floor_cells = []
    for c in cells:
        c["at_floor"] = bool(c.get("pass_at_1_mean", 1) == 0.0)
        c["near_or_at_floor_gate_5pct"] = bool(
            c.get("pass_at_1_mean", 1) <= FLOOR_GATE_THRESHOLD)
        if c["at_floor"]:
            floor_cells.append(
                f"{c['condition']}/{c['family']}/{c['horizon']}")
    gate_task_ids = sorted({s["task_id"] for s in scored if s["floor_check_gate_task"]})
    direct_long_meeting = [
        c for c in cells
        if c["condition"] == "direct" and c["family"] == "meeting"
        and c["horizon"] == "long"
    ]
    if direct_long_meeting:
        rate = direct_long_meeting[0]["pass_at_1_mean"]
        verdict = "NOT_AT_FLOOR (gate passed)" if rate > FLOOR_GATE_THRESHOLD \
            else "AT_FLOOR (gate failed -> apply Week-4 Section-13 fallback)"
    else:
        rate, verdict = None, "NO DIRECT (meeting,long) RUNS FOUND"

    # ---- spend comparison (required action 1) ------------------------------
    spend_comparison = {
        "note": "All conditions share the SAME matched token ceiling; realized "
                "spend differs by strategy. Compare pass rates at matched "
                "ceiling AND at realized spend before attributing any advantage "
                "to planning structure.",
        "per_condition": [
            {
                "condition": b["condition"],
                "mean_realized_tokens": b.get("mean_realized_tokens"),
                "mean_realized_cost_usd": b.get("mean_realized_cost_usd"),
                "pass_at_1_mean": b.get("pass_at_1_mean"),
                "pass_at_1_any": b.get("pass_at_1_any"),
            }
            for b in by_condition
        ],
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    common_meta = {
        "scorer_version": SCORER_VERSION,
        "manifest_version": manifest["manifest_version"],
        "manifest_frozen_date": manifest["frozen_date"],
        "experiment_id": records[0]["experiment_id"] if records else None,
        "mode": scored[0]["mode"] if scored else None,
        "prompt_version": scored[0]["prompt_version"] if scored else None,
        "n_records": len(scored),
        "generated_utc": now,
        "metric_definitions": {
            "pass@1 (any-run)": "fraction of tasks solved in at least 1 of the 3 runs",
            "pass@1 (mean)": "mean over task-runs of the per-run pass indicator",
            "consistency@3": "fraction of tasks with identical pass outcome and identical normalized final answer across all 3 runs",
            "checklist pass": "all frozen checks (substring/regex) pass on the text after the last 'SOLUTION:'",
        },
    }
    scored_path = out_dir / "scored_results.json"
    metrics_path = out_dir / "metrics_summary.json"
    scored_path.write_text(
        json.dumps({"metadata": common_meta, "runs": scored},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    metrics_path.write_text(
        json.dumps(
            {
                "metadata": common_meta,
                "cells": cells,
                "by_condition": by_condition,
                "floor_check": {
                    "gate": f"Direct pass@1_mean must exceed {FLOOR_GATE_THRESHOLD:.0%} "
                            f"in every cell; with 3 runs the only rate at/below "
                            f"the gate is 0%",
                    "at_floor_cells": floor_cells,
                    "long_horizon_meeting_gate": {
                        "tasks": gate_task_ids,
                        "direct_pass_at_1_mean": rate,
                        "verdict": verdict,
                    },
                },
                "spend_comparison": spend_comparison,
            },
            ensure_ascii=False, indent=2,
        ),
        encoding="utf-8",
    )

    # ---- console summary ---------------------------------------------------
    print(f"experiment {common_meta['experiment_id']} ({common_meta['mode']}) "
          f"- {len(scored)} runs scored")
    hdr = f"{'condition':<22}{'family/horizon':<20}{'p@1 any':>8}{'p@1 mean':>10}{'cons@3':>8}{'tok mean':>9}{'exh':>6}"
    print(hdr)
    print("-" * len(hdr))
    for c in cells:
        print(
            f"{c['condition']:<22}{c['family'] + '/' + c['horizon']:<20}"
            f"{c['pass_at_1_any']:>8.2f}{c['pass_at_1_mean']:>10.2f}"
            f"{c['consistency_at_3']:>8.2f}{c['mean_realized_tokens']:>9.0f}"
            f"{c['budget_exhaustion_rate']:>6.2f}"
        )
    print(
        f"\nFloor-check gate (long meeting, Direct): {rate} -> {verdict}"
    )
    if floor_cells:
        print(f"Cells at floor (0%): {floor_cells}")
    print(f"Wrote {scored_path}")
    print(f"Wrote {metrics_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
