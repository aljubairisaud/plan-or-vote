"""merge_metrics.py — build the combined P5 metrics dataset (run 8 rule):
  cells: A/B/D/E from p5_grid + C from p5_grid_c2; the defective C0 cells are
  preserved under 'c0_defective' for the deviation note. Writes results/v2/metrics_summary.json
  (after backing up the p5_grid-only summary to results/v2/metrics_summary_p5grid.json).
Read-only on raw data."""
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
import subprocess

PY = sys.executable


def score(exp, out):
    r = subprocess.run([PY, "-I", str(BASE / "scorer_v2.py"), "--experiment", exp,
                        "--manifest", "tasks_np_calendar_scaled.json", "--out-dir", str(out)],
                       capture_output=True, text=True)
    tail = [l for l in r.stdout.splitlines() if l.strip()][-1] if r.stdout.strip() else r.stderr[-200:]
    print(f"scored {exp} -> {out}: {tail}")


def main():
    v2 = BASE / "results" / "v2"
    c2 = BASE / "results" / "v2_c2"
    score("p5_grid", v2)
    score("p5_grid_c2", c2)
    shutil.copy(v2 / "metrics_summary.json", v2 / "metrics_summary_p5grid.json")
    a = json.loads((v2 / "metrics_summary.json").read_text(encoding="utf-8"))
    b = json.loads((c2 / "metrics_summary.json").read_text(encoding="utf-8"))
    c0 = [c for c in a["cells"] if c["condition"] == "checker_replan"]
    c_new = [c for c in b["cells"] if c["condition"] == "checker_replan"]
    assert len(c0) == 3 and len(c_new) == 3, (len(c0), len(c_new))
    combined = dict(a)
    combined["cells"] = [c for c in a["cells"] if c["condition"] != "checker_replan"] + c_new
    combined["cells"].sort(key=lambda c: (c["condition"], c["horizon"]))
    fr = Counter(a.get("fail_reasons", {}))
    fr.update(b.get("fail_reasons", {}))
    combined["fail_reasons"] = dict(fr)
    combined["c0_defective"] = {
        "note": "condition C as originally run (verdict parser read the first token; 0/405 replans). "
                "Kept for the deviation note only; never mixed into headline metrics (run 8).",
        "cells": c0,
        "experiment": "p5_grid (grid-config-v2)",
    }
    combined["merge_rule"] = "A/B/D/E from experiment p5_grid; C from experiment p5_grid_c2 (grid-config-v3, run 8)"
    (v2 / "metrics_summary.json").write_text(json.dumps(combined, ensure_ascii=False, indent=1), encoding="utf-8")
    print("combined metrics written:",
          f"{len(combined['cells'])} cells; C from c2; C0 preserved ({len(c0)} cells)")


if __name__ == "__main__":
    main()
