"""constraint_scoring_r7.py -- SENSITIVITY (not pre-specified): do the calendar results change if answers are
scored by the stated constraints instead of exact match on the tasks whose gold slot is ambiguous?

On 103 of the 1,000 calendar tasks the gold slot is not the earliest feasible one, so several slots satisfy
every stated constraint (near_miss_r7.py). Here, on those tasks, an answer passes if the rule-based checker
accepts its slot; on all other tasks scoring is unchanged (exact match). With --all, any feasible slot passes
on every task (upper bound). The whole primary analysis (curve, spend-matched vote, bootstrap, Holm) is rerun
unchanged by analyze_r7.main; outputs go to results/constraint_scoring/ (shipped analysis files untouched).
Usage: python r7/constraint_scoring_r7.py r7_cal_m1 [--all]
"""
import sys
from pathlib import Path

R7 = Path(__file__).resolve().parent
sys.path.insert(0, str(R7))
import analyze_r7 as A  # noqa: E402
import near_miss_r7 as N  # noqa: E402

exp = sys.argv[1]
ALL = "--all" in sys.argv
C = {t: N.constraints(N.MAN[t]["description"]) for t in N.MAN}
DUR = {t: round(float(N.MAN[t]["duration"]) * 60) for t in N.MAN}
GOLD = {t: (g["day"], N.mins(*g["start"].split(":")), N.mins(*g["end"].split(":")))
        for t in N.MAN for g in N.MAN[t]["gold_items"][:1]}
AMB = {t for t in N.MAN if N.earliest(C[t], DUR[t]) != GOLD[t]}
assert len(AMB) == 103, len(AMB)
LENIENT = set(N.MAN) if ALL else AMB
_score, _load = A.score, A.load


def score(task, ans):
    out = dict(_score(task, ans))
    t = task["task_id"]
    if not out["pass"] and t in LENIENT:
        s = N.slot_of(ans)
        out["pass"] = s is not None and N.feasible(s, C[t], DUR[t])
    return out


def load(e, _dir):
    recs = _load(e, R7 / "results")
    for r in recs:
        if r["arm"] != "V":
            r["pass"] = score(N.MAN[r["task_id"]], r["extracted_answer"])["pass"]
    return recs


A.score, A.load = score, load
out = R7 / "results" / "constraint_scoring" / ("all" if ALL else "ambiguous")
out.mkdir(parents=True, exist_ok=True)
A.main(["--experiment", exp, "--results-dir", str(out)])
