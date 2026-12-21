"""Human verification of the AI title/abstract screening (Springer AI policy: AI must not replace the
researcher's judgement; reviewers expect a human check of AI screening).

  python human_check.py make    -> HUMAN_CHECK_sheet.csv (blind: no AI label) + _key.csv (do not open)
  python human_check.py score   -> agreement, Cohen's kappa, AI recall/specificity vs the human, disagreements

Sample: 100 records, stratified, seed 682: 50 that the AI sent to full text, 50 that the AI excluded."""
import csv, json, random, sys
from pathlib import Path

HERE = Path(__file__).parent
SR = HERE.parent
SHEET, KEY = HERE / "HUMAN_CHECK_sheet.csv", HERE / "_key_do_not_open.csv"
N_EACH, SEED = 50, 682
# Round 2 (2026-12-20): fresh blind sample, 20 + 20, seed 683, none of the round-1 records (the author saw
# round-1 AI labels in the unblinded recheck). Reported next to round 1, never instead of it.
ROUND2 = "--round2" in sys.argv
if ROUND2:
    sys.argv.remove("--round2")
    R1 = {r["rid"] for r in csv.DictReader(open(KEY, encoding="utf-8"))}
    (HERE / "round2").mkdir(exist_ok=True)
    SHEET, KEY = HERE / "round2" / "HUMAN_CHECK_sheet.csv", HERE / "round2" / "_key_do_not_open.csv"
    N_EACH, SEED = 20, 683

if sys.argv[1:] == ["make"]:
    assert not SHEET.exists(), "sheet exists - refusing to overwrite the human decisions"
    rec = {r["rid"]: r for r in map(json.loads, open(SR / "records.jsonl", encoding="utf-8"))}
    ai = {r["rid"]: r for r in csv.DictReader(open(SR / "screening" / "merged.csv", encoding="utf-8"))}
    rng = random.Random(SEED)
    seen = R1 if ROUND2 else set()
    fwd = sorted(k for k, v in ai.items() if v["to_fulltext"] == "1" and k not in seen)
    exc = sorted(k for k, v in ai.items() if v["to_fulltext"] == "0" and k not in seen)
    pick = rng.sample(fwd, N_EACH) + rng.sample(exc, N_EACH)
    rng.shuffle(pick)
    with open(SHEET, "w", newline="", encoding="utf-8-sig") as f:  # BOM so Excel shows Arabic/UTF-8 correctly
        w = csv.writer(f)
        w.writerow(["n", "rid", "title", "abstract", "decision (include/exclude/unsure)", "code (I or E1-E5)", "note"])
        for i, k in enumerate(pick, 1):
            w.writerow([i, k, rec[k]["title"], rec[k]["abstract"], "", "", ""])
    with open(KEY, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rid", "A", "B", "ai_to_fulltext"])
        for k in pick:
            w.writerow([k, ai[k]["A"], ai[k]["B"], ai[k]["to_fulltext"]])
    print(f"wrote {SHEET.name} ({len(pick)} records)")

elif sys.argv[1:2] == ["score"]:  # optional 2nd arg: exported CSV from SCREEN-TOOL.html
    key = {r["rid"]: r for r in csv.DictReader(open(KEY, encoding="utf-8"))}
    rows = list(csv.DictReader(open(sys.argv[2] if len(sys.argv) > 2 else SHEET, encoding="utf-8-sig")))
    col = "decision (include/exclude/unsure)"
    todo = [r["n"] for r in rows if r[col].strip().lower() not in {"include", "exclude", "unsure"}]
    assert not todo, f"rows without a valid decision: {todo}"
    h = [r[col].strip().lower() != "exclude" for r in rows]  # include/unsure -> goes to full text (same rule as AI)
    a = [key[r["rid"]]["ai_to_fulltext"] == "1" for r in rows]
    n = len(rows)
    po = sum(x == y for x, y in zip(h, a)) / n
    pe = (sum(h) / n) * (sum(a) / n) + (1 - sum(h) / n) * (1 - sum(a) / n)
    kappa = (po - pe) / (1 - pe)
    tp = sum(x and y for x, y in zip(h, a))
    tn = sum(not x and not y for x, y in zip(h, a))
    def kap(hh, aa):
        m = len(hh); o = sum(x == y for x, y in zip(hh, aa)) / m
        e = (sum(hh) / m) * (sum(aa) / m) + (1 - sum(hh) / m) * (1 - sum(aa) / m)
        return (o - e) / (1 - e) if e < 1 else 1.0
    rng = random.Random(682); bs = []
    for _ in range(5000):  # record bootstrap for the kappa interval
        idx = [rng.randrange(n) for _ in range(n)]
        bs.append(kap([h[i] for i in idx], [a[i] for i in idx]))
    bs.sort()
    print(f"n={n} agreement={po:.1%} kappa={kappa:.3f} (95% bootstrap CI {bs[124]:.2f} to {bs[4874]:.2f})")
    print(f"AI recall of human-forwarded records = {tp}/{sum(h)}; AI specificity = {tn}/{n - sum(h)}")
    for r, x, y in zip(rows, h, a):
        if x != y:
            print(f"  DISAGREE {r['rid']}: human={'forward' if x else 'exclude'} AI={'forward' if y else 'exclude'} | {r['title'][:80]}")
else:
    sys.exit(__doc__)
