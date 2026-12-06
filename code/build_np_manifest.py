"""build_np_manifest.py — NATURAL PLAN calendar -> frozen scaled P5 manifest.

Source: vendor/natural-plan @ ca76db3 (pinned, .pinned-sha), data/calendar_scheduling.json
(1000 tasks, golden plans included; official evaluator = first 'Day, H:MM - H:MM' exact match).

Mapping decisions (P5 protocol extension, documented in EXPERIMENT-LOG run 5):
  task_id    NPC-<original key>
  family     np_calendar  (new family; ceilings added alongside calendar/meeting)
  horizon    num_people 2 -> short | 3-4 -> medium | 5-7 -> long  (num_days=1 for all
             selected tasks, so people is the only horizon axis)
  description  the task block of their prompt_0shot (from 'TASK:' onward, trailing
             'SOLUTION:' marker dropped); our frozen TASK_PREAMBLE + OUTPUT_FORMAT
             still wrap it, so the MVE answer convention ('SOLUTION: ...') is kept
             and scorer_v2 parses it unchanged.
  gold_items   scorer_v2.parse_items(golden_plan) -> single unlabeled item
             (R1 single-item rule: day + start + end must all match).
  selection    stratified 45 tasks per horizon bin, RNG seed 682, predeclared before
             any model call (same 45 tasks presented to every condition -> paired).

Usage: python build_np_manifest.py [--per-bin 45] [--out tasks_np_calendar_scaled.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from scorer_v2 import parse_items  # noqa: E402

SRC = BASE / "vendor" / "natural-plan" / "data" / "calendar_scheduling.json"
BIN_OF_PEOPLE = lambda p: "short" if p <= 2 else ("medium" if p <= 4 else "long")


def strip_prefix(golden_plan: str) -> str:
    """Drop their 'Here is the proposed time:' lead-in so the gold parses as a
    single UNLABELED item (scorer rule R1): 'Monday, 14:30 - 15:30'."""
    return re.sub(r"^\s*(here is the proposed time:?)\s*", "", golden_plan.strip(), flags=re.I)


def task_block(prompt_0shot: str) -> str:
    """Their 0-shot prompt minus its own preamble and trailing 'SOLUTION:' cue."""
    t = prompt_0shot.split("TASK:", 1)[1] if "TASK:" in prompt_0shot else prompt_0shot
    t = "TASK:" + t
    t = re.sub(r"\s*SOLUTION:\s*$", "", t.strip())
    return t.strip()


def checklist(gold_item: dict, duration_txt: str) -> list[str]:
    d, s, e = gold_item["day"], gold_item["start"], gold_item["end"]
    return [
        f"day is {d}",
        f"start is {s}",
        f"end is {e}",
        f"meeting length is {duration_txt}",
        "no participant is busy inside the slot",
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-bin", type=int, default=45)
    ap.add_argument("--out", default="tasks_np_calendar_scaled.json")
    args = ap.parse_args()

    data = json.loads(SRC.read_text(encoding="utf-8"))
    sha = hashlib.sha256(SRC.read_bytes()).hexdigest()
    bins: dict[str, list] = {"short": [], "medium": [], "long": []}
    bad_gold = 0
    for key, item in data.items():
        gold = parse_items(strip_prefix(item["golden_plan"]))
        if not gold or len(gold) != 1 or not gold[0]["day"]:
            bad_gold += 1
            continue
        dur = float(item["duration"])  # 0.5 occurs; keep exact
        dur_txt = f"{dur:g} hour(s)"
        bins[BIN_OF_PEOPLE(int(item["num_people"]))].append(
            {
                "task_id": f"NPC-{key}",
                "family": "np_calendar",
                "horizon": BIN_OF_PEOPLE(int(item["num_people"])),
                "num_people": int(item["num_people"]),
                "num_days": int(item["num_days"]),
                "duration": dur,
                "description": task_block(item["prompt_0shot"]),
                "label_optional": True,  # single unlabeled item (R1)
                "gold_items": gold,
                "golden_plan_raw": item["golden_plan"].strip(),
                "evaluation_checklist": checklist(gold[0], dur_txt),
            }
        )
    rng = random.Random(682)  # predeclared sampling seed (P5-PREP Phase 5)
    tasks = []
    for b in ("short", "medium", "long"):
        pool = sorted(bins[b], key=lambda t: t["task_id"])
        take = rng.sample(pool, min(args.per_bin, len(pool)))
        tasks.extend(sorted(take, key=lambda t: t["task_id"]))

    ids = [t["task_id"] for t in tasks]
    assert len(ids) == len(set(ids))
    full = all(args.per_bin >= len(v) for v in bins.values())  # every bin taken whole -> full grid (run 12)
    manifest = {
        "frozen": True,
        "manifest_version": "np-cal-full-v1" if full else "np-cal-scaled-v1",
        "frozen_date": datetime.now(timezone.utc).date().isoformat(),
        "source": "google-deepmind/natural-plan@ca76db3 data/calendar_scheduling.json",
        "source_sha256": sha,
        "sampling": ("FULL GRID: all 1000 tasks (min(per_bin, pool) per bin), same bins/rules as np-cal-scaled-v1"
                     if full else
                     f"stratified {args.per_bin}/bin by num_people bin (2 | 3-4 | 5-7), seed 682, predeclared"),
        "bin_pools": {b: len(bins[b]) for b in bins},
        "gold_parse_failures": bad_gold,
        "predeclared_rules": [
            "R1 single-item NP tasks: no label required; day+start+end must match exactly "
            "(parity with the official NATURAL PLAN evaluator verified by test_np_parity.py)",
            "gold lead-in 'Here is the proposed time:' stripped before parsing (label-free gold)",
            "E selection rule (Phase 7): canonical plurality vote, tie -> lowest sample index, "
            "logged as vote_tie; empty answers don't vote",
            "same 45 tasks per horizon bin presented to every condition (paired design)",
        ],
        "tasks": tasks,
    }
    out = BASE / args.out
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out.name}: {len(tasks)} tasks "
          f"({args.per_bin}/bin from pools {manifest['bin_pools']}), "
          f"gold parse failures: {bad_gold}")


if __name__ == "__main__":
    main()
