"""Reproduce every confirmatory number and the main figure of the paper from the raw logs (no API calls, no GPU).

    pip install -r requirements.txt
    python reproduce.py            # about 10-20 minutes on a laptop (10,000 bootstrap resamples per test)

Steps: merge the two Qwen batches -> re-run the pre-specified analysis for every experiment -> exploratory
near-miss analysis -> main figure -> compare each primary effect with the value reported in the paper.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CODE, RES = ROOT / "code", ROOT / "code" / "r7" / "results"
EXPS = [("r7_cal_m1", "np_calendar"), ("r7_meet_m1", "np_meeting"), ("r7_cal_m2full", "np_calendar")]


def run(*args):
    print(">", " ".join(args), flush=True)
    subprocess.run([sys.executable, "-X", "utf8", *args], cwd=CODE, check=True, stdout=subprocess.DEVNULL)


# 1. the Qwen run was executed in two batches with identical settings (300 + 700 tasks); analyse them together
m2 = RES / "experiment_r7_cal_m2full.jsonl"
if not m2.exists():
    m2.write_text("".join((RES / f"experiment_{e}.jsonl").read_text(encoding="utf-8")
                          for e in ("r7_cal_m2v", "r7_cal_m2v700")), encoding="utf-8")

# 2. reported values = the analysis files shipped with the repository
reported = {e: json.loads((RES / f"analysis_{e}.json").read_text()) for e, _ in EXPS}

# 3. re-run analyses, near-miss analysis and figure
for e, fam in EXPS:
    run("r7/analyze_r7.py", "--experiment", e, "--family", fam)
for e in ("r7_cal_m1", "r7_cal_m2full"):
    run("r7/near_miss_r7.py", e)
run("r7/plot_r7.py", str(ROOT / "fig_tokens_reliability.pdf"), *[e for e, _ in EXPS])

# 4. compare
bad = 0
for e, _ in EXPS:
    new = json.loads((RES / f"analysis_{e}.json").read_text())
    for old_r, new_r in zip(reported[e]["primary"], new["primary"]):
        ok = abs(old_r["effect"] - new_r["effect"]) < 5e-4 and old_r["p_holm"] == new_r["p_holm"]
        bad += not ok
        print(f"{'OK  ' if ok else 'DIFF'} {e:14s} {new_r['arm']} {new_r['metric']:8s} effect {new_r['effect']:+.3f} "
              f"95% CI [{new_r['ci95'][0]:+.3f}, {new_r['ci95'][1]:+.3f}] Holm p={new_r['p_holm']:.3f}")
print("ALL PRIMARY RESULTS REPRODUCED" if not bad else f"{bad} DIFFERENCES")
sys.exit(1 if bad else 0)
