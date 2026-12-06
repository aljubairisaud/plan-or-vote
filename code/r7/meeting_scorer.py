"""meeting_scorer.py — port of NATURAL PLAN's official Meeting Planning evaluator
(vendor/natural-plan/evaluate_meeting_planning.py: process_constraints,
validator_from_text, parse_text_plan), logic unchanged, minus absl/print.
A plan PASSES iff its validated score == the golden plan's score (official accuracy).
Self-check: python meeting_scorer.py  -> all 1000 golden plans must pass.
"""
from __future__ import annotations

import collections
import datetime
import json
import re
from pathlib import Path

VENDOR = Path(__file__).resolve().parent.parent / "vendor" / "natural-plan" / "data" / "meeting_planning.json"


def convert_to_time_obj(time_str: str):
    return datetime.datetime.strptime(time_str, "%I:%M%p")


def process_constraints(data):
    c = collections.defaultdict(dict)
    for name, location, times, meeting_time in data:
        c[name]["location"] = location
        c[name]["start_time"] = convert_to_time_obj(times.split("to")[0].strip())
        c[name]["end_time"] = convert_to_time_obj(times.split("to")[1].strip())
        c[name]["meeting_time"] = meeting_time
    return c


def validator_from_text(plan, processed_constraints, start_location, initial_time, dist_matrix):
    met_with = {}
    score = 0
    cur_location = start_location
    cur_time = convert_to_time_obj(initial_time)
    for step in plan:
        try:
            if step.startswith("You start"):
                continue
            elif step.startswith("You travel"):
                destination = step.split("travel to ")[1].split(" in")[0].strip()
                cur_time = cur_time + datetime.timedelta(minutes=dist_matrix[cur_location][destination])
                cur_location = destination
            elif step.startswith("You wait"):
                raw_end_time = step.split("wait until ")[1].split(".")[0].strip()
                end_time = convert_to_time_obj(raw_end_time)
                if end_time <= cur_time:
                    raise ValueError("Cannot go backwards in time")
                cur_time = end_time
            elif step.startswith("You meet"):
                person = step.split("meet ")[1].split(" for")[0].strip()
                if person in met_with:
                    raise ValueError("already met")
                met_with[person] = 1
                new_time = cur_time + datetime.timedelta(minutes=processed_constraints[person]["meeting_time"])
                if (cur_location == processed_constraints[person]["location"]
                        and cur_time >= processed_constraints[person]["start_time"]
                        and new_time <= processed_constraints[person]["end_time"]):
                    score += 1
                    cur_time = new_time
                else:
                    raise ValueError("Invalid meeting time or location")
            else:
                raise ValueError("Unknown plan format")
        except (ValueError, KeyError, IndexError):  # official catches ValueError; Key/Index = malformed step, same effect (stop)
            break
    return score


def parse_text_plan(plan: str):
    prefix = "SOLUTION:"
    if prefix in plan:
        plan = plan[plan.find(prefix) + len(prefix):].strip()
    return [s.strip() for s in plan.split(".") if s.strip()]


def gold_score(task: dict) -> int:
    start_location, initial_time = task["constraints"][0]
    cons = process_constraints(task["constraints"][1:])
    return validator_from_text(task["golden_plan"], cons, start_location, initial_time, task["dist_matrix"])


def score_meeting(answer_text: str, task: dict) -> dict:
    start_location, initial_time = task["constraints"][0]
    cons = process_constraints(task["constraints"][1:])
    steps = parse_text_plan(answer_text or "")
    s = validator_from_text(steps, cons, start_location, initial_time, task["dist_matrix"])
    g = task.get("gold_score")
    if g is None:
        g = gold_score(task)
    return {"pass": s == g, "score": s, "gold_score": g,
            "fail_reason": None if s == g else ("no_final_answer" if not steps else "fewer_valid_meetings")}


_MEET = re.compile(r"You meet (.+?) for (\d+) minutes from (\d{1,2}:\d{2}[AP]M) to (\d{1,2}:\d{2}[AP]M)")


def canonical_meeting(answer_text: str) -> str:
    """Vote key: the ordered list of meetings (person, start, end); '' if none."""
    steps = parse_text_plan(answer_text or "")
    keys = []
    for st in steps:
        m = _MEET.search(st)
        if m:
            keys.append(f"{m.group(1).strip().lower()}@{m.group(3)}-{m.group(4)}")
    return " > ".join(keys)


if __name__ == "__main__":
    d = json.loads(VENDOR.read_text(encoding="utf-8"))
    ok = 0
    for k, v in d.items():
        text = "SOLUTION: " + " ".join(v["golden_plan"])
        ok += score_meeting(text, v)["pass"]
    print(f"gold-pass {ok}/{len(d)}")
    assert ok == len(d)
