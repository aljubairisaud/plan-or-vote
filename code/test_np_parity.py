"""test_np_parity.py — scorer_v2 vs the official NATURAL PLAN evaluator.

Parity claim (P5 gate 'scoring validity'): on every NATURAL PLAN calendar task,
scorer_v2's single-item structural match and their first-regex exact match agree,
for golden answers and for perturbed (wrong day / wrong start / wrong end) answers.

Run: python test_np_parity.py   (offline, no API)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from scorer_v2 import parse_items  # noqa: E402

SRC = BASE / "vendor" / "natural-plan" / "data" / "calendar_scheduling.json"

# --- their evaluator, verbatim logic (evaluate_calendar_scheduling.py) ---------
THEIR_RE = re.compile(r"[A-Za-z]+, [0-9]+:[0-9]+ - [0-9]+:[0-9]+")


def hour_to_num(hr: str) -> float:
    return float(hr.split(":")[0]) + (0.5 if hr.split(":")[1] == "30" else 0.0)


def their_parse(response: str):
    strs = THEIR_RE.findall(response)
    if not strs:
        return "", -1, -1
    day, hours = strs[0].split(",")[0].strip(), strs[0].split(",")[1].strip()
    a, b = hours.split("-")[0].strip(), hours.split("-")[1].strip()
    return day, hour_to_num(a), hour_to_num(b)


def their_match(resp: str, gold: str) -> bool:
    r, s = their_parse(resp), their_parse(gold)
    return r == s


def ours_match(answer: str, gold: str) -> bool:
    """scorer_v2 rule R1 for a single unlabeled item: day + start + end all equal.
    The gold's 'Here is the proposed time:' lead-in is stripped first (adapter rule),
    and the model candidate is a plain 'SOLUTION: Monday, 14:30 - 15:30' line."""
    strip = lambda s: re.sub(r"^\s*(here is the proposed time:?)\s*", "", s.strip(), flags=re.I)
    a, g = parse_items(answer), parse_items(strip(gold))
    if not a or not g or len(a) != 1 or len(g) != 1:
        return False
    if g[0]["label"]:  # gold must parse label-free (R1)
        return False
    return (a[0]["day"], a[0]["start"], a[0]["end"]) == (g[0]["day"], g[0]["start"], g[0]["end"])


def perturb(gold: str, kind: str) -> str:
    strip = lambda s: re.sub(r"^\s*(here is the proposed time:?)\s*", "", s.strip(), flags=re.I)
    gold = strip(gold)
    day, hours = gold.split(",")[0].strip(), gold.split(",")[1].strip().rstrip()
    a, b = hours.split(" - ")
    if kind == "day":
        day = {"Monday": "Tuesday", "Tuesday": "Wednesday"}.get(day, "Monday")
    elif kind == "start":
        h, m = int(a.split(":")[0]), a.split(":")[1]
        a = f"{h + 1:02d}:{m}"
    elif kind == "end":
        h, m = int(b.split(":")[0]), b.split(":")[1]
        b = f"{h + 1:02d}:{m}"
    elif kind == "nosolution":
        return "I cannot find a slot."  # no time range at all
    return f"{day}, {a} - {b}"


def main() -> int:
    data = json.loads(SRC.read_text(encoding="utf-8"))
    disagree_gold = disagree_perturb = unparsed_gold = 0
    n = 0
    for item in data.values():
        gold = item["golden_plan"].strip()
        g_items = parse_items(gold)
        if len(g_items) != 1 or not g_items[0]["day"]:
            unparsed_gold += 1
            continue
        n += 1
        cand_ok = "SOLUTION: " + gold  # our convention: answer behind SOLUTION marker
        if their_match(gold, gold) != ours_match(cand_ok, gold):
            disagree_gold += 1
        for kind in ("day", "start", "end", "nosolution"):
            p = perturb(gold, kind)
            if their_match(p, gold) != ours_match("SOLUTION: " + p, gold):
                disagree_perturb += 1
                if disagree_perturb < 4:
                    print("DISAGREE", kind, repr(p), repr(gold))
    print(f"tasks checked           : {n} (gold unparseable by ours: {unparsed_gold})")
    print(f"golden-answer disagreements : {disagree_gold}")
    print(f"perturbed disagreements     : {disagree_perturb}")
    assert unparsed_gold == 0, "our parser must read every golden plan"
    assert disagree_gold == 0 and disagree_perturb == 0, "PARITY FAILED"
    print("PARITY OK: scorer_v2 == official NATURAL PLAN evaluator on gold + perturbations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
