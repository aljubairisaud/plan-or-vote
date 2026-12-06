"""offline_old_data.py — PRIOR, NON-CONFIRMATORY evidence (data collected before R7_PRESPEC).

From results/experiment_p8_full.jsonl (gpt-4o-mini, 1,000 calendar tasks x seeds 201-203,
arm a_vote5 logged all 5 samples; arm a_t03 = direct at temperature 0.3):
  V1, V3, V5 = plurality vote over the first k logged samples (R7 vote rule: canonical answers,
  ties -> lowest index, empty answers do not vote).
  Spend of V_k is APPROXIMATE: the n=5 call reports only total completion tokens, so
  V_k tokens = prompt + completion_total * k/5 (flagged in the output).
Outputs pass/run, pass^3, pass@3, tokens with 95% task-bootstrap CIs (10,000, seed 682)
-> r7/results/prior_vote_curve_p8.json
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from run_r7 import plurality, score  # noqa: E402

SEEDS = [201, 202, 203]


def main():
    man = json.loads((HERE.parent / "tasks_np_calendar_full.json").read_text(encoding="utf-8"))
    tasks = {t["task_id"]: t for t in man["tasks"]}
    S = {}
    with open(HERE.parent / "results" / "experiment_p8_full.jsonl", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            t = tasks[r["task_id"]]
            if r["arm"] == "a_vote5":
                samp, u = r["vote_samples"], r["usage"]
                for k in (1, 3, 5):
                    ans, _ = plurality(t, samp[:k])
                    S.setdefault(f"V{k}", {}).setdefault(r["task_id"], {})[r["seed"]] = (
                        bool(score(t, ans)["pass"]), u["prompt_tokens"] + u["completion_tokens"] * k / 5)
            elif r["arm"] == "a_t03":
                S.setdefault("T03", {}).setdefault(r["task_id"], {})[r["seed"]] = (
                    bool(score(t, r["extracted_answer"])["pass"]), r["realized_tokens"])
    tids = sorted(set.intersection(*[{t for t, d in v.items() if all(s in d for s in SEEDS)} for v in S.values()]))
    rng = np.random.default_rng(682)
    idx = rng.integers(0, len(tids), size=(10_000, len(tids)))
    out = {"label": "PRIOR / NON-CONFIRMATORY (p8_full, collected 2026-11-09/10, before R7_PRESPEC)",
           "tokens_note": "V_k tokens approximate: prompt + total completion * k/5", "n_tasks": len(tids), "series": {}}
    print(out["label"], "| tasks:", len(tids))
    for name in ("T03", "V1", "V3", "V5"):
        a = np.array([[S[name][t][s][0] for s in SEEDS] for t in tids], float)
        tok = np.array([[S[name][t][s][1] for s in SEEDS] for t in tids], float).mean(1)
        res = {}
        for m, x in (("pass_run", a.mean(1)), ("pass3", a.min(1)), ("pass_at3", a.max(1)), ("tokens", tok)):
            b = x[idx].mean(1)
            res[m] = float(x.mean())
            res[m + "_ci"] = [float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))]
        out["series"][name] = res
        print(f"  {name:4s} tokens {res['tokens']:6.0f}  pass/run {res['pass_run']:.3f} {res['pass_run_ci']}  "
              f"pass^3 {res['pass3']:.3f} {res['pass3_ci']}  pass@3 {res['pass_at3']:.3f}")
    d = HERE / "results"
    d.mkdir(exist_ok=True)
    (d / "prior_vote_curve_p8.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
