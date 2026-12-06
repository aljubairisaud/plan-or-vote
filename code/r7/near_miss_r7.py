"""near_miss_r7.py — EXPLORATORY (R7_PRESPEC: near-miss analysis; no confirmatory claim).
Offline, no API calls. For one R7 calendar experiment:
  1. rule-based constraint checker (busy blocks, work hours, duration, "not on day / before / after"),
     validated: earliest checker-feasible slot must equal gold on (almost) every task;
  2. classify every wrong answer (no parse, wrong day, conflict, same-day earlier/later, ...), by people/days;
  3. checker-filtered sampling: per V run, first of the 7 samples the checker accepts (else V1),
     and plurality vote over checker-accepted samples -> pass/run vs V1 / V7.
Usage: python r7/near_miss_r7.py r7_cal_m1   -> results/near_miss_<exp>.json
"""
import ast, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

R7 = Path(__file__).resolve().parent
sys.path.insert(0, str(R7.parent))
sys.stdout.reconfigure(encoding="utf-8")
from scorer_v2 import parse_items, score_answer  # noqa: E402

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]
T = r"(\d{1,2}):(\d{2})"
MAN = {t["task_id"]: t for t in json.loads((R7.parent / "tasks_np_calendar_full.json").read_text(encoding="utf-8"))["tasks"]}


def mins(h, m):
    return int(h) * 60 + int(m)


def constraints(desc):
    """-> (days, work (s,e), blocked {day: [(s,e)]}). Preferences are treated as hard (gold respects them)."""
    head = desc.split("Here are the existing schedules")[0]
    days = [d for d in DAYS if d in head.lower()] or ["monday"]
    w = re.search(T + r" to " + T, head)
    work = (mins(*w.group(1, 2)), mins(*w.group(3, 4))) if w else (540, 1020)
    blocked = defaultdict(list)
    body = desc.split("Here are the existing schedules")[-1].split("Find a time")[0]
    for sent in re.split(r"(?<=[.;])\s+|\n", body):
        low = sent.lower()
        for m in re.finditer(r"(monday|tuesday|wednesday|thursday|friday) during ([^;]*?)(?=,\s*(?:monday|tuesday|wednesday|thursday|friday)\b|;|$)", low):
            for r in re.finditer(T + r" to " + T, m.group(2)):
                blocked[m.group(1)].append((mins(*r.group(1, 2)), mins(*r.group(3, 4))))
        if re.search(r"(not|avoid more meetings).*\bon (monday|tuesday|wednesday|thursday|friday)", low) and "during" not in low:
            for m in re.finditer(r"on (monday|tuesday|wednesday|thursday|friday)(?: (before|after) " + T + ")?", low):
                d, side = m.group(1), m.group(2)
                if side is None:
                    blocked[d].append((0, 24 * 60))
                else:
                    t = mins(m.group(3), m.group(4))
                    blocked[d].append((0, t) if side == "before" else (t, 24 * 60))
    return days, work, blocked


def feasible(slot, c, dur):
    days, (ws, we), blocked = c
    d, s, e = slot
    return d in days and ws <= s and e <= we and e - s == dur and all(e <= bs or s >= be for bs, be in blocked[d])


def earliest(c, dur):
    for d in c[0]:
        for s in range(c[1][0], c[1][1] - dur + 1, 5):
            if feasible((d, s, s + dur), c, dur):
                return d, s, s + dur
    return None


def slot_of(ans):
    it = parse_items(ans or "")
    if not it:
        return None
    i = it[0]
    try:
        return i["day"], mins(*i["start"].split(":")), mins(*i["end"].split(":"))
    except Exception:
        return None


def main(exp):
    recs = [json.loads(l) for l in (R7 / "results" / f"experiment_{exp}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    C = {t: constraints(MAN[t]["description"]) for t in MAN}
    DUR = {t: round(float(MAN[t]["duration"]) * 60) for t in MAN}
    gold = {t: (g["day"], mins(*g["start"].split(":")), mins(*g["end"].split(":"))) for t in MAN for g in MAN[t]["gold_items"][:1]}
    valid = sum(earliest(C[t], DUR[t]) == gold[t] for t in MAN)
    print(f"checker validation: earliest feasible == gold on {valid}/{len(MAN)} tasks")

    cls, by_np, by_nd, early_h, amb = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter), [], defaultdict(Counter)
    AMB = {t for t in MAN if earliest(C[t], DUR[t]) != gold[t]}  # several valid slots; gold is not the earliest
    assert all(feasible(gold[t], C[t], DUR[t]) for t in MAN), "checker rejects a gold slot"
    for r in recs:
        amb[r["arm"]]["runs_on_ambiguous"] += r["task_id"] in AMB
        amb[r["arm"]]["pass_on_ambiguous"] += r["task_id"] in AMB and str(r["pass"]) == "True"
    for r in recs:
        arm, t = r["arm"], r["task_id"]
        if str(r["pass"]) == "True":
            continue
        s, g = slot_of(r["extracted_answer"]), gold[t]
        if s is None:
            k = "no_parse"
        elif s[0] != g[0]:
            k = "wrong_day_feasible" if feasible(s, C[t], DUR[t]) else "wrong_day_conflict"
        elif s[2] - s[1] != DUR[t]:
            k = "wrong_duration"
        elif feasible(s, C[t], DUR[t]):
            k = "same_day_feasible_" + ("earlier" if s[1] < g[1] else "later")
        else:
            k = "same_day_conflict_" + ("earlier" if s[1] < g[1] else "later")
            if s[1] < g[1] and arm == "V":
                early_h.append((g[1] - s[1]) / 60)
        cls[arm][k] += 1
        by_np[(arm, MAN[t]["num_people"])][k] += 1
        by_nd[(arm, MAN[t]["num_days"])][k] += 1
        amb[arm]["wrong_on_ambiguous"] += t in AMB
        amb[arm]["wrong_feasible_on_ambiguous"] += t in AMB and "feasible" in k

    # checker-filtered sampling on V runs (7 samples each)
    agg = Counter()
    for r in recs:
        if r["arm"] != "V":
            continue
        t = r["task_id"]
        samples = ast.literal_eval(r["vote_samples"]) if isinstance(r["vote_samples"], str) else r["vote_samples"]
        okf = [slot_of(a) is not None and feasible(slot_of(a), C[t], DUR[t]) for a in samples]
        first_ok = next((a for a, o in zip(samples, okf) if o), samples[0])
        acc = [slot_of(a) for a, o in zip(samples, okf) if o]
        vote_ok = None
        if acc:
            top = Counter(acc).most_common(1)[0][0]
            vote_ok = next(a for a, o in zip(samples, okf) if o and slot_of(a) == top)
        agg["n"] += 1
        agg["v1"] += score_answer(samples[0], MAN[t])["pass"]
        agg["v7"] += str(r["pass"]) == "True"
        agg["first_feasible"] += score_answer(first_ok, MAN[t])["pass"]
        agg["vote_feasible"] += score_answer(vote_ok or samples[0], MAN[t])["pass"]
        agg["any_feasible"] += bool(acc)
        agg["v1_rejected"] += not okf[0]
        agg["v1_wrong_and_rejected"] += (not okf[0]) and not score_answer(samples[0], MAN[t])["pass"]
        agg["v1_wrong"] += not score_answer(samples[0], MAN[t])["pass"]
    n = agg["n"]
    filt = {k: agg[k] / n for k in ("v1", "v7", "first_feasible", "vote_feasible", "any_feasible")}
    filt["checker_recall_on_wrong_v1"] = agg["v1_wrong_and_rejected"] / max(1, agg["v1_wrong"])
    out = {"experiment": exp, "label": "exploratory", "checker_valid_tasks": valid, "n_tasks": len(MAN),
           "wrong_answer_classes": {a: dict(c) for a, c in cls.items()},
           "ambiguous_tasks": len(AMB), "ambiguous_people": dict(Counter(MAN[t]["num_people"] for t in AMB)),
           "ambiguous_days": dict(Counter(MAN[t]["num_days"] for t in AMB)), "ambiguous_by_arm": {a: dict(c) for a, c in amb.items()},
           "V_wrong_by_people": {str(k[1]): dict(v) for k, v in sorted(by_np.items()) if k[0] == "V"},
           "V_wrong_by_days": {str(k[1]): dict(v) for k, v in sorted(by_nd.items()) if k[0] == "V"},
           "V_median_hours_early_conflict": sorted(early_h)[len(early_h) // 2] if early_h else None,
           "checker_filtered_V": filt, "n_V_runs": n}
    (R7 / "results" / f"near_miss_{exp}.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "r7_cal_m1")
