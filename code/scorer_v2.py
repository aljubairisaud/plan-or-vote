"""scorer_v2.py — entity-bound structural scorer (P4 repair Phase 2, REPAIR-PLAN).

Fixes the instructor's Week-5 evaluation actions 1 and 4:
  - names/days/times bound to the correct entities (structural set equality
    against gold_items, up to declared interchangeability)
  - deliberately invalid negative cases verified to FAIL (test_p4.py)
  - MEET-L-02 entity fix + revalidation via tasks_calendar_v2.json

Differences from scorer.py (v1, preserved untouched):
  - scores ONLY record['extracted_answer'] (no raw_output fallback: an empty
    B/C final answer can no longer be recovered from a plan/checker reply)
  - pass = one-to-one match of parsed (label, day, start, end) items against
    the gold set; substring checks survive only as failure-reason diagnostics
  - metrics: pass@1_mean, consistency@3 (ALL 3 runs pass; seeds {101,102,103}
    each exactly once, else task = incomplete), any_of_3,
    answer_agreement@3 (identical canonical answers; exploratory)
  - emits results/v2/scored_results.json, metrics_summary.json,
    rescore_diff.csv (v1 vs v2 per changed run)

Usage:
  python scorer_v2.py --experiment mve_main [--manifest tasks_calendar_v2.json]
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SCORER_VERSION = "scorer-v2-2026-10-19"
SEEDS_EXPECTED = {101, 102, 103}
SOLUTION_MARKER = "SOLUTION:"
FLOOR_GATE_THRESHOLD = 0.05

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
TIME_RANGE_RE = re.compile(
    r"(\d{1,2}):(\d{2})\s*(?:to|-|–|until)\s*(\d{1,2}):(\d{2})", re.IGNORECASE)
WEEKDAY_RE = re.compile(r"\b(" + "|".join(WEEKDAYS) + r"s?)\b", re.IGNORECASE)
# item separators: ';', newline, or ',' followed by a weekday (case-insensitive)
SPLIT_RE = re.compile(
    r"\s*[;\n]\s*|\s*,\s*(?=(?:" + "|".join(WEEKDAYS) + r")\b)", re.IGNORECASE)


def norm(s: str) -> str:
    return " ".join((s or "").split()).lower()


def hm(h: str, m: str) -> str:
    return f"{int(h):02d}:{m}"


# ---------------------------------------------------------------- parsing
def parse_items(answer: str) -> list[dict] | None:
    """Parse an answer into item dicts {label, day, start, end}.

    Returns [] for an empty/no-SOLUTION answer (caller records no_final_answer),
    None for an item that has a time range but no parseable weekday (wrong_day).
    Items split on ';', newline, or ',' followed by a weekday. A fragment
    without a time range (e.g. a parenthetical "(not Friday)") is not an item.
    """
    text = (answer or "").strip()
    if not text:
        return []
    raw = SPLIT_RE.split(text)
    items = []
    for frag in raw:
        frag = frag.strip().rstrip(".").strip()
        if not frag:
            continue
        m = TIME_RANGE_RE.search(frag)
        if not m:
            continue  # prose/parenthetical, not an item
        wd = WEEKDAY_RE.search(frag)
        label = TIME_RANGE_RE.sub(" ", frag)
        label = WEEKDAY_RE.sub(" ", label)
        label = norm(re.sub(r"[^a-z0-9 ]+", " ", label.lower()))
        item = {
            "label": label,
            "day": (wd.group(1).lower() if wd else None),
            "start": hm(m.group(1), m.group(2)),
            "end": hm(m.group(3), m.group(4)),
        }
        items.append(item)
    return items


def bind_label(label: str, gold_item: dict) -> bool:
    """True if the parsed item label binds to this gold item's label/aliases."""
    if not gold_item["label"]:
        return True  # single-item gold with no label (R1)
    candidates = [gold_item["label"]] + gold_item.get("aliases", [])
    gl = norm(re.sub(r"[^a-z0-9 ]+", " ", gold_item["label"].lower()))
    for c in candidates:
        c = norm(c)
        if not c:
            continue
        if c in label or label in c or (gl and gl in label) or (label and label in gl):
            return True
    return False


def expansions(gold_items: list[dict], interchangeable: list[list[str]]) -> list[list[dict]]:
    """All valid gold orderings under declared interchangeable label groups."""
    groups = [g for g in interchangeable if len(g) == 2]
    if not groups:
        return [gold_items]
    out = []
    for combo in itertools.product(*[[False, True] for _ in groups]):
        gi = [dict(x) for x in gold_items]
        for (a, b), swap in zip(groups, combo):
            if swap:
                ia = next(i for i, x in enumerate(gi) if x["label"] == a)
                ib = next(i for i, x in enumerate(gi) if x["label"] == b)
                # labels keep identity; the two items exchange time slots
                for k in ("day", "start", "end"):
                    gi[ia][k], gi[ib][k] = gi[ib][k], gi[ia][k]
        out.append(gi)
    return out


# ---------------------------------------------------------------- scoring
def score_answer(answer: str, task: dict) -> dict:
    """Structural verdict + first-failure reason. Never repairs values."""
    gold = task["gold_items"]
    items = parse_items(answer)
    if items is None:
        return {"pass": False, "fail_reason": "unparseable_item"}
    if not items:
        return {"pass": False, "fail_reason": "no_final_answer"}
    # R5 forbidden day
    fd = task.get("forbid_day")
    if fd and any(i["day"] == fd for i in items):
        return {"pass": False, "fail_reason": f"forbidden_day_{fd}"}
    # R2 room requirement
    room = task.get("require_room")
    if room and room not in norm(answer):
        return {"pass": False, "fail_reason": "room_missing"}
    if len(items) != len(gold):
        return {"pass": False, "fail_reason": "item_count_mismatch",
                "n_items": len(items), "n_gold": len(gold)}
    # day present on every item?
    if any(i["day"] is None for i in items):
        return {"pass": False, "fail_reason": "missing_day"}
    label_required = not task.get("label_optional")
    if label_required and any(not i["label"] for i in items):
        return {"pass": False, "fail_reason": "unlabeled_item"}
    # one-to-one match against some valid gold expansion
    label_opt = task.get("label_optional")
    for gexp in expansions(gold, task.get("interchangeable", [])):
        used = [False] * len(items)
        ok = True
        for g in gexp:
            hit = None
            for j, it in enumerate(items):
                if used[j]:
                    continue
                if it["day"] != g["day"]:
                    continue
                if it["start"] != g["start"] or it["end"] != g["end"]:
                    continue
                if not label_opt and not bind_label(it["label"], g):
                    continue
                hit = j
                break
            if hit is None:
                ok = False
                break
            used[hit] = True
        if ok and all(used):
            return {"pass": True, "fail_reason": None}
    # diagnose the closest failure reason
    for g in gold:
        cand = [i for i in items if bind_label(i["label"], g)]
        if cand and not any(
            c["day"] == g["day"] and c["start"] == g["start"] and c["end"] == g["end"]
            for c in cand
        ):
            return {"pass": False, "fail_reason": "wrong_slot_for_label"}
    return {"pass": False, "fail_reason": "no_item_match"}


def canonical(items: list[dict] | None) -> str:
    if not items:
        return ""
    return "; ".join(sorted(
        f"{i['label']}|{i['day']}|{i['start']}-{i['end']}" for i in items))


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


# ---------------------------------------------------------------- metrics
def cell_metrics(runs_by_task: dict) -> dict:
    n_tasks, n_incomplete = len(runs_by_task), 0
    eligible = {tid: runs for tid, runs in runs_by_task.items()
                if sorted(r["seed"] for r in runs) == sorted(SEEDS_EXPECTED)}
    n_incomplete = n_tasks - len(eligible)
    if not eligible:
        return {"n_tasks": n_tasks, "n_eligible": 0, "n_incomplete": n_incomplete}
    p_any = p_all = cons = agree = 0.0
    for runs in eligible.values():
        flags = [r["pass"] for r in sorted(runs, key=lambda r: r["seed"])]
        p_any += any(flags)
        p_all += all(flags)
        if all(flags):
            cons += 1
        if len({r["canonical_answer"] for r in runs}) == 1:
            agree += 1
    n = len(eligible)
    return {
        "n_tasks": n_tasks, "n_eligible": n, "n_incomplete": n_incomplete,
        "pass_at_1_mean": round(p_all / n, 4),
        "pass_at_1_any": round(p_any / n, 4),
        "consistency_at_3": round(cons / n, 4),
        "answer_agreement_at_3": round(agree / n, 4),
        "mean_realized_tokens": round(
            sum(r["realized_tokens"] for r in eligible.values() for r in r)
            / max(1, 3 * n), 1),
        "mean_realized_cost_usd": round(
            sum(r["realized_cost_usd"] for r in eligible.values() for r in r)
            / max(1, 3 * n), 8),
        "budget_exhaustion_rate": round(
            sum(int(r["budget_exhausted"]) for r in eligible.values() for r in r)
            / max(1, 3 * n), 4),
    }


CONDITION_ORDER = ["direct", "plan_then_act", "direct_spend_matched"]
CONDITION_LABEL = {
    "direct": "A Direct (baseline)",
    "plan_then_act": "B Plan-then-act",
    "direct_spend_matched": "E Direct spend-matched (diagnostic control)",
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="P4 scorer v2 (entity-bound)")
    ap.add_argument("--experiment", required=True)
    ap.add_argument("--manifest", default="tasks_calendar_v2.json")
    ap.add_argument("--out-dir", default=str(BASE_DIR / "results" / "v2"))
    args = ap.parse_args(argv)

    p = Path(args.experiment)
    jsonl_path = p if p.suffix == ".jsonl" and p.exists() else (
        BASE_DIR / "results" / f"experiment_{args.experiment}.jsonl")
    if not jsonl_path.exists():
        print("No results file:", jsonl_path)
        return 1
    manifest = json.loads((BASE_DIR / args.manifest).read_text(encoding="utf-8"))
    tasks = {t["task_id"]: t for t in manifest["tasks"]}
    records = load_jsonl(jsonl_path)
    v1_scored = None
    v1_path = BASE_DIR / "results" / "scored_results.json"
    if v1_path.exists():
        v1_scored = {(
            r["task_id"], r["condition"], r["seed"]): r["pass"]
            for r in json.loads(v1_path.read_text(encoding="utf-8"))["runs"]}

    scored, diff_rows = [], []
    for r in records:
        task = tasks[r["task_id"]]
        # v2 rule: score ONLY the designated final answer (no raw_output fallback)
        answer = r.get("extracted_answer") or ""
        verdict = score_answer(answer, task)
        items = parse_items(answer)
        can = canonical(items if items else [])
        row = {
            "experiment_id": r["experiment_id"], "task_id": r["task_id"],
            "family": r["family"], "horizon": r["horizon"],
            "floor_check_gate_task": r.get("floor_check_gate_task", False),
            "condition": r["condition"], "seed": r["seed"],
            "extracted_answer": answer, "parsed_items": items,
            "canonical_answer": can,
            "pass": verdict["pass"], "fail_reason": verdict["fail_reason"],
            "budget_exhausted": r.get("budget_exhausted", False),
            "realized_tokens": r.get("realized_tokens", 0),
            "realized_cost_usd": r.get("realized_cost_usd", 0.0),
        }
        scored.append(row)
        if v1_scored is not None:
            key = (r["task_id"], r["condition"], r["seed"])
            if key in v1_scored and v1_scored[key] != verdict["pass"]:
                diff_rows.append({
                    "task": r["task_id"], "condition": r["condition"],
                    "seed": r["seed"], "v1_pass": v1_scored[key],
                    "v2_pass": verdict["pass"],
                    "reason": verdict["fail_reason"] or "v2 structural match"})

    cell_runs = defaultdict(lambda: defaultdict(list))
    cond_runs = defaultdict(lambda: defaultdict(list))
    for s in scored:
        cell_runs[(s["condition"], s["family"], s["horizon"])][s["task_id"]].append(s)
        cond_runs[s["condition"]][s["task_id"]].append(s)

    cells = [{"condition": c, "condition_label": CONDITION_LABEL.get(c, c),
              "family": f, "horizon": h, **cell_metrics(bt)}
             for (c, f, h), bt in sorted(cell_runs.items())]
    by_condition = []
    for cond in CONDITION_ORDER:
        if cond in cond_runs:
            by_condition.append({
                "condition": cond,
                "condition_label": CONDITION_LABEL.get(cond, cond),
                **cell_metrics(cond_runs[cond]),
                "total_realized_cost_usd": round(
                    sum(s["realized_cost_usd"] for s in scored
                        if s["condition"] == cond), 6)})

    # fail-reason histogram (diagnostic)
    reasons = defaultdict(int)
    for s in scored:
        if not s["pass"]:
            reasons[s["fail_reason"]] += 1

    # R2 dual count: CAL-M-01 passes ignoring the room rule
    dual = {"cal_m_01_pass_with_room_rule": 0, "cal_m_01_pass_without_room_rule": 0}
    cal_m01 = tasks.get("CAL-M-01")
    for s in scored:
        if s["task_id"] != "CAL-M-01":
            continue
        t_no_room = dict(cal_m01)
        t_no_room.pop("require_room", None)
        v2 = score_answer(s["extracted_answer"], t_no_room)["pass"]
        dual["cal_m_01_pass_without_room_rule"] += int(v2)
        dual["cal_m_01_pass_with_room_rule"] += int(s["pass"])

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta = {
        "scorer_version": SCORER_VERSION,
        "manifest_version": manifest["manifest_version"],
        "experiment_id": records[0]["experiment_id"] if records else None,
        "n_records": len(scored), "generated_utc": now,
        "predeclared_rules": manifest["predeclared_rules"],
        "metric_definitions": {
            "pass": "one-to-one structural match of parsed (label,day,start,end) items vs gold set (declared interchangeability applied)",
            "pass@1_mean": "eligible tasks with all-3-seed passes / eligible (all-pass convention)",
            "consistency_at_3": "eligible tasks passing seeds {101,102,103} each exactly once",
            "answer_agreement_at_3": "identical canonical answer across the 3 seeds (exploratory)",
            "incomplete": "task lacks exactly seeds {101,102,103}; excluded from metrics, listed",
        },
    }
    (out_dir / "scored_results.json").write_text(
        json.dumps({"metadata": meta, "runs": scored}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    (out_dir / "metrics_summary.json").write_text(
        json.dumps({"metadata": meta, "cells": cells,
                    "by_condition": by_condition,
                    "fail_reasons": dict(reasons),
                    "dual_count_rules": dual}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    with (out_dir / "rescore_diff.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["task", "condition", "seed",
                                          "v1_pass", "v2_pass", "reason"])
        w.writeheader()
        w.writerows(diff_rows)

    print(f"experiment {meta['experiment_id']} — {len(scored)} runs scored ({SCORER_VERSION})")
    for c in cells:
        print(f"{c['condition']:<22}{c['family'] + '/' + c['horizon']:<20}"
              f"p@1 {c.get('pass_at_1_mean', 0):>6.2f}  cons@3 {c.get('consistency_at_3', 0):>6.2f}"
              f"  agree {c.get('answer_agreement_at_3', 0):>6.2f}"
              f"  incomplete {c.get('n_incomplete', 0)}")
    print("fail reasons:", dict(reasons))
    print("CAL-M-01 dual count:", dual)
    print(f"v1->v2 flips: {len(diff_rows)} (see rescore_diff.csv)")
    print("Wrote", out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
