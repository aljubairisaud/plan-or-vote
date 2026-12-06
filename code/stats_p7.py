"""stats_p7.py — statistical formalization of P5 + P7 (pre-registered analysis).

Per-arm (P7) and per-condition (P5):
  - Wilson 95% CI on pass/run
  - task-level bootstrap 95% CI on consistency@3 (all-3) and any-of-3
  - paired comparisons vs each P7-internal direct-family baseline (a_t03, a_t00) separately —
    k-matched (3 runs each); pooling them would compare all/any-of-6 vs all/any-of-3,
    and P5-internal (direct), via task-level McNemar (exact binomial) on per-task
    solved-any indicator + paired bootstrap on consistency
Paired = same 135 tasks, so tests are within-subject.
Usage: python stats_p7.py   (writes results/v2_p7/stats_p7.json + prints)
"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")
from scorer_v2 import score_answer  # noqa: E402

BASE = Path(__file__).resolve().parent
# full manifest is a superset of scaled (same ids, gold, descriptions — checked 2026-11-11)
MAN = {t["task_id"]: t for t in json.loads((BASE / "tasks_np_calendar_full.json").read_text(encoding="utf-8"))["tasks"]}
BOOT_N = 10000
RNG = random.Random(682)


def load(exp):
    return [json.loads(l) for l in (BASE / "results" / f"experiment_{exp}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def wilson(k, n, z=1.96):
    if n == 0:
        return (0, 0, 0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, c - h, c + h


def per_task(recs, key="pass"):
    by = defaultdict(dict)
    for r in recs:
        r["pass"] = score_answer(r["extracted_answer"], MAN[r["task_id"]])["pass"]
        # key by (arm, seed): pooled arms share seed values (run-11 addendum bug)
        by[r["task_id"]][(r.get("arm") or r.get("condition"), r["seed"])] = r["pass"]
    all3, any3 = {}, {}
    for t, d in by.items():
        if len(d) >= 3:
            v = list(d.values())
            all3[t] = all(v)
            any3[t] = any(v)
    return all3, any3


def boot_ci(vals: dict, n=BOOT_N):
    items = list(vals.values())
    out = []
    for _ in range(n):
        out.append(sum(RNG.choices(items, k=len(items))) / len(items))
    out.sort()
    return sum(items) / len(items), out[int(.025 * n)], out[int(.975 * n)]


def mcnemar_exact(a: dict, b: dict):
    """paired on task indicator: b01=better only a, b10=better only b"""
    b01 = sum(1 for t in a if a[t] and not b[t])
    b10 = sum(1 for t in a if not a[t] and b[t])
    n = b01 + b10
    if n == 0:
        return b01, b10, 1.0
    k = min(b01, b10)
    p = 2 * sum(math.comb(n, i) for i in range(0, k + 1)) * 0.5 ** n
    return b01, b10, min(1.0, p)


def paired_boot_diff(a: dict, b: dict, n=BOOT_N):
    tasks = sorted(a)
    da, db = [], []
    for _ in range(n):
        idx = RNG.choices(tasks, k=len(tasks))
        da.append(sum(a[t] for t in idx) / len(idx))
        db.append(sum(b[t] for t in idx) / len(idx))
    diffs = sorted(x - y for x, y in zip(da, db))
    return diffs[int(.025 * n)], diffs[int(.975 * n)]


def main():
    out = {"config": {"boot_n": BOOT_N, "seed": 682, "note": "Wilson on run-level pass; task-bootstrap on all3/any3; exact McNemar paired on tasks"}}
    p7 = load("p7_s1")
    p5 = load("p5_grid")
    p5c = load("p5_grid_c2")

    arms = {}
    for r in p7:
        arms.setdefault(r["arm"], []).append(r)
    for r in p5:
        arms.setdefault("p5_" + r["condition"], []).append(r)
    for r in p5c:
        arms.setdefault("p5_" + r["condition"], []).append(r)


    print(f"{'arm':16s} {'pass/run [Wilson 95%]':30s} {'all-3 [boot 95%]':30s} {'any-3 [boot 95%]'}")
    out["arms"] = {}
    for name in ["a_vote5", "a_vrerank5", "a_bstrict", "a_json", "a_t03", "a_t00",
                 "p5_direct", "p5_plan_then_act", "p5_decompose", "p5_checker_replan", "p5_direct_spend_matched"]:
        rs = arms[name]
        k = sum(score_answer(r["extracted_answer"], MAN[r["task_id"]])["pass"] for r in rs)
        p, lo, hi = wilson(k, len(rs))
        a3, y3 = per_task(rs)
        m_a3, a3_lo, a3_hi = boot_ci(a3)
        m_y3, y3_lo, y3_hi = boot_ci(y3)
        print(f"{name:16s} {p:.3f} [{lo:.3f}, {hi:.3f}]        {m_a3:.3f} [{a3_lo:.3f}, {a3_hi:.3f}]        {m_y3:.3f} [{y3_lo:.3f}, {y3_hi:.3f}]")
        out["arms"][name] = {"pass": p, "pass_ci": [lo, hi], "all3": m_a3, "all3_ci": [a3_lo, a3_hi],
                             "any3": m_y3, "any3_ci": [y3_lo, y3_hi]}

    for base in ("a_t03", "a_t00"):
        base_all3, base_any3 = per_task(arms[base])
        print(f"\nPaired tests vs P7 direct-family baseline {base} (k-matched, 3 runs each):")
        out[f"vs_{base}"] = {}
        for name in ["a_vote5", "a_vrerank5", "a_bstrict", "a_json"]:
            a3, y3 = per_task(arms[name])
            b01, b10, pv = mcnemar_exact(y3, base_any3)
            dlo, dhi = paired_boot_diff(a3, base_all3)
            # each metric judged on its own test: all-3 by bootstrap CI, any-3 by McNemar
            all3 = "UP" if dlo > 0 else ("DOWN" if dhi < 0 else "ns")
            any3 = "ns" if pv >= .05 else ("UP" if b01 > b10 else "DOWN")
            print(f"  {name:12s} any-of-3: +{b01}/-{b10} McNemar p={pv:.4f} [{any3}]   "
                  f"all-3 diff [{dlo:+.3f}, {dhi:+.3f}] [{all3}]")
            out[f"vs_{base}"][name] = {"b01": b01, "b10": b10, "p": pv, "all3_diff_ci": [dlo, dhi],
                                       "all3": all3, "any3": any3}

    # P5-internal: best strategy vs direct (same-seed paired)
    print("\nP5 internal paired (same seeds 101-103): B, C(fixed), D, E vs A")
    out["p5_internal"] = {}
    a5, y5a = per_task(arms["p5_direct"])
    for name in ["p5_plan_then_act", "p5_checker_replan", "p5_decompose", "p5_direct_spend_matched"]:
        a3, y3 = per_task(arms[name])
        b01, b10, pv = mcnemar_exact(y3, y5a)
        dlo, dhi = paired_boot_diff(a3, a5)
        print(f"  {name:20s} any: +{b01}/-{b10} p={pv:.4f}   all-3 diff [{dlo:+.3f}, {dhi:+.3f}]")
        out["p5_internal"][name] = {"b01": b01, "b10": b10, "p": pv, "all3_diff_ci": [dlo, dhi]}

    # vote5 vs P5 direct across experiments (different seeds - unpaired but paired-by-task)
    v3, _ = per_task(arms["a_vote5"])
    b01, b10, pv = mcnemar_exact(arms and per_task(arms["a_vote5"])[1], y5a)
    dlo, dhi = paired_boot_diff(v3, a5)
    print(f"\nvote5 vs P5-A (cross-experiment, task-paired): any +{b01}/-{b10} p={pv:.4f}; all-3 diff [{dlo:+.3f}, {dhi:+.3f}]")
    out["vote5_vs_p5A"] = {"p": pv, "all3_diff_ci": [dlo, dhi]}

    # P8 full grid (1000 tasks, same seeds 201-203 both arms -> fully paired)
    p8 = {}
    for r in load("p8_full"):
        p8.setdefault(r["arm"], []).append(r)
    v, vy = per_task(p8["a_vote5"])
    b, by_ = per_task(p8["a_t03"])
    b01, b10, pv = mcnemar_exact(vy, by_)
    dlo, dhi = paired_boot_diff(v, b)
    print(f"\nP8 n={len(v)} vote5 vs t03: all-3 {sum(v.values())/len(v):.3f} vs {sum(b.values())/len(b):.3f} "
          f"diff [{dlo:+.3f}, {dhi:+.3f}]; any +{b01}/-{b10} p={pv:.4f}")
    out["p8_vote5_vs_t03"] = {"n_tasks": len(v), "all3": [sum(v.values()) / len(v), sum(b.values()) / len(b)],
                              "all3_diff_ci": [dlo, dhi], "any_b01": b01, "any_b10": b10, "any_p": pv}

    # POST-HOC (run 15): vote5's first sample is a plain direct@0.7 draw (same prompt, same seed)
    # -> a temperature-0.7 single-sample baseline on all 1000 tasks without new API calls
    virt = [dict(r, extracted_answer=r["vote_samples"][0]) for r in p8["a_vote5"]]
    d, dy = per_task(virt)
    k = sum(score_answer(r["extracted_answer"], MAN[r["task_id"]])["pass"] for r in virt)
    out["p8_virtual_direct07"] = {"pass": k / len(virt), "all3": sum(d.values()) / len(d),
                                  "any3": sum(dy.values()) / len(dy)}
    print(f"P8 post-hoc direct@0.7 (vote5 sample 0): pass {k/len(virt):.3f} all-3 {sum(d.values())/len(d):.3f} "
          f"any {sum(dy.values())/len(dy):.3f}")
    for name, (x, xy) in (("a_t03", (b, by_)), ("a_vote5", (v, vy))):
        b01, b10, pv = mcnemar_exact(xy, dy)
        dlo, dhi = paired_boot_diff(x, d)
        print(f"  {name} vs direct@0.7: all-3 diff [{dlo:+.3f}, {dhi:+.3f}]; any +{b01}/-{b10} p={pv:.4f}")
        out[f"p8_{name}_vs_direct07"] = {"all3_diff_ci": [dlo, dhi], "any_b01": b01, "any_b10": b10, "any_p": pv}
    hz = {}
    for name, x in (("a_vote5", v), ("a_t03", b), ("direct07", d)):
        for h in ("short", "medium", "long"):
            ids = [t for t in x if MAN[t]["horizon"] == h]
            hz.setdefault(name, {})[h] = {"n": len(ids), "all3": sum(x[t] for t in ids) / len(ids)}
    out["p8_by_horizon"] = hz

    (BASE / "results" / "v2_p7" / "stats_p7.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("\nwrote results/v2_p7/stats_p7.json")


if __name__ == "__main__":
    main()
