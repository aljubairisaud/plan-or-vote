"""Build tasks_calendar_v2.json from frozen v1 — Phase 2 manifest (REPAIR-PLAN).

Adds per-task gold_items [{label, aliases, day, start, end}] for structural,
entity-bound scoring; interchangeable groups (MEET-L-01 A/B); forbid_day rules
(CAL-M-03, MEET-S-02); require_room (CAL-M-01). Fixes MEET-L-02 entities 7->5
(instructor decision D-2 default: relabel, honest fix; the task names 5 people).

Predeclared scoring rules (recorded BEFORE any v2 run; see EXPERIMENT-LOG):
  R1 single-item tasks: no label required; exactly one slot; day+range must match.
  R2 CAL-M-01: room label required (D-3 default = fail; both counts reported).
  R3 multi-item tasks: every item needs a bound label alias; no order-only binding.
  R4 MEET-L-01: session A/B interchangeable.
  R5 forbid_day: any parsed item on the forbidden day fails (parenthetical
     remarks like "(not Friday)" are not items — no time range — so they pass).
"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
v1 = json.loads((HERE / "tasks_calendar.json").read_text(encoding="utf-8"))

GOLD = {
    "CAL-S-01": [{"label": "", "aliases": [], "day": "monday", "start": "15:00", "end": "16:00"}],
    "CAL-S-02": [{"label": "", "aliases": [], "day": "monday", "start": "10:00", "end": "11:00"}],
    "CAL-M-01": [{"label": "", "aliases": [], "day": "tuesday", "start": "14:00", "end": "15:00"}],
    "CAL-M-02": [{"label": "", "aliases": [], "day": "wednesday", "start": "09:00", "end": "10:00"}],
    "CAL-M-03": [{"label": "", "aliases": [], "day": "thursday", "start": "13:00", "end": "14:30"}],
    "CAL-L-01": [{"label": "", "aliases": [], "day": "friday", "start": "11:00", "end": "12:00"}],
    "CAL-L-02": [{"label": "", "aliases": [], "day": "thursday", "start": "16:00", "end": "17:00"}],
    "MEET-S-01": [{"label": "group call", "aliases": ["call"], "day": "monday", "start": "19:00", "end": "19:30"}],
    "MEET-S-02": [{"label": "dinner", "aliases": [], "day": "tuesday", "start": "18:00", "end": "19:30"}],
    "MEET-M-01": [
        {"label": "full-group sync", "aliases": ["full group sync", "sync"], "day": "monday", "start": "10:00", "end": "11:00"},
        {"label": "subgroup working session", "aliases": ["working session", "subgroup session"], "day": "monday", "start": "13:00", "end": "14:00"},
    ],
    "MEET-M-02": [
        {"label": "nour", "aliases": [], "day": "monday", "start": "10:00", "end": "10:30"},
        {"label": "hana", "aliases": [], "day": "monday", "start": "10:30", "end": "11:00"},
        {"label": "zain", "aliases": [], "day": "monday", "start": "14:00", "end": "14:30"},
    ],
    "MEET-L-01": [
        {"label": "session a", "aliases": ["working session a", "meeting a"], "day": "friday", "start": "09:00", "end": "10:30"},
        {"label": "session b", "aliases": ["working session b", "meeting b"], "day": "friday", "start": "10:30", "end": "12:00"},
        {"label": "closing session", "aliases": ["closing", "meeting closing", "closing meeting"], "day": "friday", "start": "14:00", "end": "14:30"},
    ],
    "MEET-L-02": [
        {"label": "alpha", "aliases": [], "day": "monday", "start": "09:00", "end": "09:45"},
        {"label": "beta", "aliases": [], "day": "monday", "start": "11:00", "end": "11:45"},
        {"label": "gamma", "aliases": [], "day": "monday", "start": "15:00", "end": "15:45"},
    ],
    "MEET-L-03": [
        {"label": "group call", "aliases": [], "day": "tuesday", "start": "18:00", "end": "19:00"},
        {"label": "venue visit", "aliases": [], "day": "wednesday", "start": "10:00", "end": "11:00"},
        {"label": "photographer call", "aliases": ["photographer"], "day": "wednesday", "start": "11:30", "end": "12:00"},
    ],
}
INTERCHANGEABLE = {"MEET-L-01": [["session a", "session b"]]}
REQUIRE_ROOM = {"CAL-M-01": "neom"}
FORBID_DAY = {"CAL-M-03": "friday", "MEET-S-02": "thursday"}
# single-item tasks: label not required (R1)
SINGLE_ITEM_LABEL_OPTIONAL = {
    "CAL-S-01", "CAL-S-02", "CAL-M-01", "CAL-M-02", "CAL-M-03",
    "CAL-L-01", "CAL-L-02", "MEET-S-01", "MEET-S-02",
}

tasks = []
for t in v1["tasks"]:
    t = dict(t)
    tid = t["task_id"]
    t["gold_items"] = GOLD[tid]
    if tid == "MEET-L-02":
        t["entities"] = 5
        t["horizon_length"] = 5
        t["v2_change_note"] = ("entities 7->5 (was mislabeled: task names 5 people "
                               "- Dalia, Amal, Bassam, Eyad, Firas; decision D-2, relabel)")
    if tid in INTERCHANGEABLE:
        t["interchangeable"] = INTERCHANGEABLE[tid]
    if tid in REQUIRE_ROOM:
        t["require_room"] = REQUIRE_ROOM[tid]
    if tid in FORBID_DAY:
        t["forbid_day"] = FORBID_DAY[tid]
    if tid in SINGLE_ITEM_LABEL_OPTIONAL:
        t["label_optional"] = True
    tasks.append(t)

out = {
    "manifest_version": "tasks-v2",
    "frozen": True,
    "frozen_date": "2026-10-19",
    "supersedes": "tasks-v1 (2026-10-03); v1 preserved unchanged; changes logged in EXPERIMENT-LOG.md",
    "changes_from_v1": [
        "gold_items added to every task (entity-bound structural scoring)",
        "MEET-L-02 entities 7->5 relabel (D-2)",
        "interchangeable [session a, session b] on MEET-L-01 (R4)",
        "require_room neom on CAL-M-01 (R2)",
        "forbid_day on CAL-M-03 (friday) and MEET-S-02 (thursday) (R5)",
        "label_optional on single-item tasks (R1)",
    ],
    "predeclared_rules": [
        "R1 single-item tasks: no label required; exactly one slot; day+range must match",
        "R2 CAL-M-01: room label required; both with/without-room counts reported",
        "R3 multi-item tasks: every item needs a bound label alias; no order-only binding",
        "R4 MEET-L-01: session A/B interchangeable",
        "R5 forbid_day: any parsed item on the forbidden day fails; parentheticals without time ranges are not items",
    ],
    "domain": v1["domain"],
    "design_note": v1["design_note"],
    "floor_check_gate": v1["floor_check_gate"],
    "tasks": tasks,
}
dest = HERE / "tasks_calendar_v2.json"
dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("WROTE", dest, f"({len(tasks)} tasks)")
