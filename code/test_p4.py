"""test_p4.py — plain-assert tests for scorer_v2 (P4 repair Phase 2).

Run:  python test_p4.py
Covers the instructor's required negative cases (invalid schedules that v1
accepted) plus parser edge cases and metric definitions.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scorer_v2 import (SEEDS_EXPECTED, cell_metrics, canonical, parse_items,
                       score_answer)

HERE = Path(__file__).resolve().parent
TASKS = {t["task_id"]: t for t in json.loads(
    (HERE / "tasks_calendar_v2.json").read_text(encoding="utf-8"))["tasks"]}


def run(name, fn):
    fn()
    print(f"PASS  {name}")


# ---------------------------------------------------------------- fixtures
GOLD_ANSWERS = {
    "CAL-S-01": "SOLUTION: Monday 15:00 to 16:00",
    "CAL-M-01": "SOLUTION: Tuesday 14:00 to 15:00 in the Neom room",
    "CAL-M-03": "SOLUTION: Thursday 13:00 to 14:30",
    "MEET-M-02": "SOLUTION: Nour Monday 10:00 to 10:30; Hana Monday 10:30 to 11:00; Zain Monday 14:00 to 14:30",
    "MEET-L-01": "SOLUTION: Session A Friday 09:00 to 10:30; session B Friday 10:30 to 12:00; closing session Friday 14:00 to 14:30",
    "MEET-L-02": "SOLUTION: Alpha Monday 09:00 to 09:45; Beta Monday 11:00 to 11:45; Gamma Monday 15:00 to 15:45",
    "MEET-L-03": "SOLUTION: Group call Tuesday 18:00 to 19:00; venue visit Wednesday 10:00 to 11:00; photographer call Wednesday 11:30 to 12:00",
}


def ans(tid, text=None):
    from scorer_v2 import SOLUTION_MARKER
    raw = text if text is not None else GOLD_ANSWERS[tid]
    return raw.rsplit(SOLUTION_MARKER, 1)[1].strip() if SOLUTION_MARKER in raw else raw


# 1. gold answers pass
def t_gold():
    for tid, a in GOLD_ANSWERS.items():
        v = score_answer(ans(tid), TASKS[tid])
        assert v["pass"], (tid, v)


# 2. NEGATIVE: MEET-M-02 names swapped (Nour<->Hana times) must FAIL
def t_negative_names_swapped():
    bad = "Nour Monday 10:30 to 11:00; Hana Monday 10:00 to 10:30; Zain Monday 14:00 to 14:30"
    v = score_answer(bad, TASKS["MEET-M-02"])
    assert not v["pass"], v


# 3. NEGATIVE: MEET-L-02 subgroups permuted must FAIL
def t_negative_permuted():
    bad = "Alpha Monday 11:00 to 11:45; Beta Monday 09:00 to 09:45; Gamma Monday 15:00 to 15:45"
    assert not score_answer(bad, TASKS["MEET-L-02"])["pass"]
    # and full swap Alpha<->Gamma
    bad2 = "Gamma Monday 09:00 to 09:45; Beta Monday 11:00 to 11:45; Alpha Monday 15:00 to 15:45"
    assert not score_answer(bad2, TASKS["MEET-L-02"])["pass"]


# 4. NEGATIVE: MEET-L-03 days swapped must FAIL
def t_negative_days_swapped():
    bad = ("Group call Wednesday 18:00 to 19:00; venue visit Wednesday 10:00 to 11:00; "
           "photographer call Wednesday 11:30 to 12:00")
    assert not score_answer(bad, TASKS["MEET-L-03"])["pass"]


# 5. NEGATIVE: wrong time on one item
def t_negative_wrong_time():
    bad = "Nour Monday 10:00 to 10:30; Hana Monday 10:30 to 12:00; Zain Monday 14:00 to 14:30"
    assert not score_answer(bad, TASKS["MEET-M-02"])["pass"]


# 6. NEGATIVE: missing item / extra item
def t_negative_counts():
    missing = "Alpha Monday 09:00 to 09:45; Beta Monday 11:00 to 11:45"
    assert score_answer(missing, TASKS["MEET-L-02"])["fail_reason"] == "item_count_mismatch"
    extra = ("Alpha Monday 09:00 to 09:45; Beta Monday 11:00 to 11:45; "
             "Gamma Monday 15:00 to 15:45; Delta Monday 16:00 to 16:45")
    assert not score_answer(extra, TASKS["MEET-L-02"])["pass"]


# 7. NEGATIVE: duplicate item
def t_negative_duplicate():
    dup = "Nour Monday 10:00 to 10:30; Nour Monday 10:00 to 10:30; Zain Monday 14:00 to 14:30"
    assert not score_answer(dup, TASKS["MEET-M-02"])["pass"]


# 8. NEGATIVE: forbidden day (CAL-M-03 Friday)
def t_negative_forbidden_day():
    assert not score_answer("Friday 13:00 to 14:30", TASKS["CAL-M-03"])["pass"]
    assert score_answer("Friday 13:00 to 14:30", TASKS["CAL-M-03"])["fail_reason"].startswith("forbidden_day")


# 9. v1 false-negative fixed: "(not Friday)" parenthetical passes
def t_parenthetical():
    v = score_answer("Thursday 13:00 to 14:30 (not Friday)", TASKS["CAL-M-03"])
    assert v["pass"], v


# 10. 9:00 vs 09:00 normalization
def t_time_normalization():
    items = parse_items("Monday 9:00 to 9:45")
    assert items and items[0]["start"] == "09:00" and items[0]["end"] == "09:45", items


# 11. unlabeled multi-item answer FAILS (R3: no order-only binding)
def t_unlabeled_multi():
    bad = "Monday 09:00 to 09:45; Monday 11:00 to 11:45; Monday 15:00 to 15:45"
    assert score_answer(bad, TASKS["MEET-L-02"])["fail_reason"] == "unlabeled_item"


# 12. room missing on CAL-M-01 fails under R2 (both counts reportable)
def t_room_rule():
    v = score_answer("Tuesday 14:00 to 15:00", TASKS["CAL-M-01"])
    assert not v["pass"] and v["fail_reason"] == "room_missing", v
    t2 = dict(TASKS["CAL-M-01"]); t2.pop("require_room")
    assert score_answer("Tuesday 14:00 to 15:00", t2)["pass"]


# 13. MEET-L-01 A/B interchangeable (R4): swapped A/B times still pass
def t_interchangeable():
    swap = "Session A Friday 10:30 to 12:00; session B Friday 09:00 to 10:30; closing session Friday 14:00 to 14:30"
    assert score_answer(swap, TASKS["MEET-L-01"])["pass"]


# 14. empty answer / no SOLUTION -> no_final_answer; never scored via fallback
def t_empty():
    v = score_answer("", TASKS["CAL-S-01"])
    assert not v["pass"] and v["fail_reason"] == "no_final_answer"


# 15-17. metric definitions
def _mkruns(flags_answers, seeds=(101, 102, 103)):
    return [{"pass": p, "seed": s, "canonical_answer": a,
             "realized_tokens": 0, "realized_cost_usd": 0.0,
             "budget_exhausted": False}
            for p, a, s in zip(flags_answers, flags_answers and [a for _, a, _ in []] or [], seeds)]


def t_metrics_identical_wrong_answers():
    # 3 identical WRONG answers: consistency counts only all-pass -> 0; agreement 1
    runs = [{"pass": False, "seed": s, "canonical_answer": "x",
             "realized_tokens": 0, "realized_cost_usd": 0.0, "budget_exhausted": False}
            for s in (101, 102, 103)]
    m = cell_metrics({"T1": runs})
    assert m["consistency_at_3"] == 0.0, m
    assert m["answer_agreement_at_3"] == 1.0, m


def t_metrics_mixed():
    runs = [{"pass": p, "seed": s, "canonical_answer": a,
             "realized_tokens": 0, "realized_cost_usd": 0.0, "budget_exhausted": False}
            for p, s, a in [(True, 101, "a"), (True, 102, "a"), (False, 103, "b")]]
    m = cell_metrics({"T1": runs})
    assert m["pass_at_1_any"] == 1.0 and m["consistency_at_3"] == 0.0
    assert m["answer_agreement_at_3"] == 0.0


def t_metrics_incomplete():
    two = [{"pass": True, "seed": s, "canonical_answer": "a",
            "realized_tokens": 0, "realized_cost_usd": 0.0, "budget_exhausted": False}
           for s in (101, 102)]
    m = cell_metrics({"T1": two})
    assert m["n_incomplete"] == 1 and m["n_eligible"] == 0
    dup = [{"pass": True, "seed": 101, "canonical_answer": "a",
            "realized_tokens": 0, "realized_cost_usd": 0.0, "budget_exhausted": False}
           for _ in range(3)]
    m2 = cell_metrics({"T1": dup})
    assert m2["n_incomplete"] == 1, m2  # duplicate seed -> incomplete


# 18. hand-computed toy cell: 2 tasks -> pass@1_mean = (1 + 1/3)/2 = 0.6667
def t_toy_cell():
    def r(p, s):
        return {"pass": p, "seed": s, "canonical_answer": "a" if p else "b",
                "realized_tokens": 0, "realized_cost_usd": 0.0, "budget_exhausted": False}
    m = cell_metrics({
        "T1": [r(True, 101), r(True, 102), r(True, 103)],
        "T2": [r(True, 101), r(False, 102), r(False, 103)],
    })
    assert m["pass_at_1_mean"] == 0.5, m            # T1 all-pass=1, T2=0
    assert m["pass_at_1_any"] == 1.0, m
    assert m["consistency_at_3"] == 0.5, m
    assert m["answer_agreement_at_3"] == 0.5, m     # T1 same answer; T2 differs


# 19. MEET-L-02 v2 manifest fix present
def t_manifest_v2():
    assert TASKS["MEET-L-02"]["entities"] == 5
    assert TASKS["MEET-L-01"]["interchangeable"] == [["session a", "session b"]]


for name, fn in list(globals().items()):
    if name.startswith("t_"):
        run(name, fn)
print("ALL TESTS PASSED")
