"""failure_analysis.py — reproducible failure/robustness analyses from raw logs (no API calls).

  1. plan/decompose answer leakage in B and D (EXPERIMENT-LOG run 9)
  2. wrong-mode autopsy: tasks where >=2/3 direct seeds agree on the same WRONG slot (run 13)
  3. checker quality and budget-guard binding in the C re-run (runs 8, 15)
Usage: python failure_analysis.py   (writes results/v2_p7/failure_analysis.json + prints)
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
sys.stdout.reconfigure(encoding="utf-8")
from run_grid import checker_says_fail  # noqa: E402
from run_mve import extract_solution  # noqa: E402
from scorer_v2 import canonical, parse_items, score_answer  # noqa: E402

MAN = {t["task_id"]: t for t in json.loads((BASE / "tasks_np_calendar_full.json").read_text(encoding="utf-8"))["tasks"]}
SCALED = [t["task_id"] for t in json.loads((BASE / "tasks_np_calendar_scaled.json").read_text(encoding="utf-8"))["tasks"]]


def load(exp):
    return [json.loads(l) for l in (BASE / "results" / f"experiment_{exp}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def ok(ans, tid):
    return score_answer(ans, MAN[tid])["pass"]


def minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def leakage(p5):
    out = {}
    for cond, step in (("plan_then_act", "plan"), ("decompose", "decompose")):
        rs = [r for r in p5 if r["condition"] == cond]
        leak = [r for r in rs if "SOLUTION:" in next(c["output"] for c in r["calls"] if c["kind"] == step)]
        same = sum(extract_solution(next(c["output"] for c in r["calls"] if c["kind"] == step)).strip()
                   == r["extracted_answer"].strip() for r in leak)
        clean = [r for r in rs if r not in leak]
        out[cond] = {"n": len(rs), "leak": len(leak), "leak_rate": len(leak) / len(rs),
                     "final_identical_to_step1": same / len(leak),
                     "pass_leak": sum(ok(r["extracted_answer"], r["task_id"]) for r in leak) / len(leak),
                     "pass_no_leak": sum(ok(r["extracted_answer"], r["task_id"]) for r in clean) / len(clean)}
    return out


def autopsy(p5, p7):
    by = defaultdict(list)
    for r in p5:
        if r["condition"] == "direct":
            by[r["task_id"]].append(r["extracted_answer"])
    immune = {}
    for t, answers in by.items():
        wrong = [canonical(parse_items(a)) for a in answers if a.strip() and not ok(a, t)]
        wrong = [w for w in wrong if w]
        if wrong:
            slot, k = Counter(wrong).most_common(1)[0]
            if k >= 2:
                immune[t] = slot
    feats = {"same_day": 0, "same_duration": 0, "earlier": 0, "later": 0, "on_hour": 0}
    early_h = []
    for t, slot in immune.items():
        _, day, span = slot.split("|")
        s, e = span.split("-")
        g = MAN[t]["gold_items"][0]
        feats["same_day"] += day == g["day"]
        feats["same_duration"] += minutes(e) - minutes(s) == minutes(g["end"]) - minutes(g["start"])
        delta = minutes(s) - minutes(g["start"])
        if day == g["day"]:
            feats["earlier"] += delta < 0
            feats["later"] += delta > 0
            if delta < 0:
                early_h.append(-delta / 60)
        feats["on_hour"] += s.endswith(":00")
    horizon = {h: {"immune": sum(MAN[t]["horizon"] == h for t in immune),
                   "tasks": sum(MAN[t]["horizon"] == h for t in by)} for h in ("short", "medium", "long")}
    stay0 = {}
    for arm in ("a_vote5", "a_t03"):
        solved = defaultdict(int)
        for r in p7:
            if r["arm"] == arm and r["task_id"] in immune:
                solved[r["task_id"]] += ok(r["extracted_answer"], r["task_id"])
        stay0[arm] = sum(solved[t] == 0 for t in immune) / len(immune)
    return {"n_tasks": len(by), "immune": len(immune), "features": feats,
            "median_hours_early": statistics.median(early_h) if early_h else None,
            "horizon": horizon, "stay_0of3_rate": stay0}


def checker(c2):
    tp = fn = fp = tn = 0
    for r in c2:
        first = extract_solution(r["calls"][0]["output"])
        chk = next((c for c in r["calls"] if c["kind"] == "check"), None)
        if chk is None:
            continue
        says_fail = checker_says_fail(chk["output"])
        wrong = not ok(first, r["task_id"])
        tp += wrong and says_fail
        fn += wrong and not says_fail
        fp += (not wrong) and says_fail
        tn += (not wrong) and not says_fail
    kinds = Counter(sum(c["kind"] == "replan" for c in r["calls"]) for r in c2)
    guard = {h: sum(r["budget_exhausted"] for r in c2 if r["horizon"] == h) / sum(r["horizon"] == h for r in c2)
             for h in ("short", "medium", "long")}
    return {"recall_fail_on_wrong": tp / (tp + fn), "false_alarm_on_right": fp / (fp + tn),
            "confusion": {"tp": tp, "fn": fn, "fp": fp, "tn": tn},
            "replan_calls_executed": dict(sorted(kinds.items())),
            "budget_guard_rate_by_horizon": guard,
            "max_realized_over_ceiling": max(r["realized_tokens"] / r["ceiling_tokens"] for r in c2)}


def main():
    p5, c2, p7 = load("p5_grid"), load("p5_grid_c2"), load("p7_s1")
    out = {"leakage": leakage(p5), "autopsy": autopsy(p5, p7), "checker_c2": checker(c2)}
    print(json.dumps(out, indent=1))
    (BASE / "results" / "v2_p7" / "failure_analysis.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
