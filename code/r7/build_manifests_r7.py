"""build_manifests_r7.py — R7 inputs from the vendored NATURAL PLAN data (offline).
  r7/tasks_np_meeting_full.json : 1000 Meeting Planning tasks (prompt_0shot, constraints,
                                  dist_matrix, golden_plan, gold_score), horizon by #people
                                  (1-3 short, 4-6 medium, 7-10 long)
  r7/cal_5shot.json             : {calendar task_id: benchmark prompt_5shot} for arm S5
"""
import hashlib
import json
from collections import Counter
from pathlib import Path

from meeting_scorer import gold_score

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "vendor" / "natural-plan" / "data"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    src = DATA / "meeting_planning.json"
    d = json.loads(src.read_text(encoding="utf-8"))
    tasks = []
    for k, v in d.items():
        n = v["num_people"]
        tasks.append({"task_id": "NPM-" + k, "family": "np_meeting",
                      "horizon": "short" if n <= 3 else ("medium" if n <= 6 else "long"),
                      "num_people": n, "prompt_0shot": v["prompt_0shot"],
                      "constraints": v["constraints"], "dist_matrix": v["dist_matrix"],
                      "golden_plan": v["golden_plan"], "gold_score": gold_score(v),
                      "evaluation_checklist": ["official validator score == golden score"]})
    zero = sum(t["gold_score"] == 0 for t in tasks)
    m = {"frozen": True, "manifest_version": "np-meet-full-v1", "frozen_date": "2026-12-04",
         "source": "vendor/natural-plan/data/meeting_planning.json", "source_sha256": sha(src),
         "tasks": tasks}
    (HERE / "tasks_np_meeting_full.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    print("meeting tasks", len(tasks), Counter(t["horizon"] for t in tasks), "gold_score==0:", zero)

    cal = json.loads((DATA / "calendar_scheduling.json").read_text(encoding="utf-8"))
    man = json.loads((HERE.parent / "tasks_np_calendar_full.json").read_text(encoding="utf-8"))
    s5 = {t["task_id"]: cal[t["task_id"].removeprefix("NPC-")]["prompt_5shot"] for t in man["tasks"]}
    (HERE / "cal_5shot.json").write_text(json.dumps(s5, ensure_ascii=False), encoding="utf-8")
    # the 5-shot prompt must end with this task's own description
    bad = [tid for tid, p in s5.items()
           if p.rstrip().rsplit("TASK:", 1)[1].split("SOLUTION:")[0].split()[:12]
           != next(t for t in man["tasks"] if t["task_id"] == tid)["description"].removeprefix("TASK:").split()[:12]]
    print("cal 5-shot prompts", len(s5), "mismatched task text:", len(bad))


if __name__ == "__main__":
    main()
