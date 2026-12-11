"""analyze_r7.py — R7_PRESPEC sections 5-7 for one experiment file.

  outcomes : pass/run, pass^3 (all 3 seeds), pass@3 (any seed), tokens/run (prompt+completion, all calls)
  V_k      : prefix plurality vote over the first k of the 7 logged samples; spend = vote prompt tokens
             + completion tokens of those k samples; the shared ceiling caps V_k (samples beyond the
             ceiling are not used; counted as cap hit)
  primary  : P in {B,C,D} minus spend-matched vote (linear interpolation between the two V_k
             bracketing P's mean spend; nearest end point if outside, flagged); per-task difference;
             95% percentile task bootstrap (10,000, seed 682; mean spends re-computed in each resample);
             two-sided bootstrap p; Holm over the family; TOST equivalence: 90% CI inside +-0.05
  secondary: T0-A, S5-A, Bb-B, Bb-vote(matched); Holm within the family
             (M1 has no A arm: A := V1, the first sample of the V call; Qwen keeps a real A arm)
  extras   : cap-hit rate per arm, tokens-vs-reliability curve points with 95% CIs
Usage: python r7/analyze_r7.py --experiment r7_m1_cal [--family np_calendar]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from run_r7 import R7_CONFIG, plurality, score  # noqa: E402

B_N, SEED, MARGIN = 10_000, 682, 0.05
METRICS = ("pass3", "pass_run")


def load(exp: str, results_dir: Path):
    """One log file, or experiment_<id>.partN.jsonl parts in order (GitHub 100 MB file limit)."""
    p = results_dir / f"experiment_{exp}.jsonl"
    parts = [p] if p.exists() else sorted(results_dir.glob(f"experiment_{exp}.part*.jsonl"),
                                          key=lambda q: int(q.name.split(".part")[1].split(".")[0]))
    assert parts, f"no log for {exp} in {results_dir}"
    return [json.loads(l) for q in parts for l in q.read_text(encoding="utf-8").splitlines() if l.strip()]


def vote_runs(rec: dict, task: dict, ks, prompt_per_sample=False):  # True = sensitivity: each sample pays the prompt again (as k separate calls would)
    """Expand one V record into V_k pseudo-runs."""
    samples, toks, ptok = rec["vote_samples"], rec["sample_completion_tokens"], rec["vote_prompt_tokens"] or 0
    if not toks or any(t is None for t in toks):  # fallback: split API total by characters (flagged)
        tot = rec["usage"]["completion_tokens"]
        L = [max(1, len(s)) for s in samples]
        toks = [tot * l / sum(L) for l in L]
    out = {}
    for k in ks:
        used, spend = 0, ptok
        for j in range(k):
            extra = ptok if (prompt_per_sample and j > 0) else 0
            if spend + extra + toks[j] > rec["ceiling_tokens"]:
                break
            spend += extra + toks[j]
            used += 1
        ans, _ = plurality(task, samples[:used])
        out[f"V{k}"] = {"pass": bool(score(task, ans)["pass"]) if used else False,
                        "tokens": spend, "cap_hit": used < k}
    return out


def table(recs, tasks_by_id, ks, prompt_per_sample=False):
    """series -> task -> seed -> (pass, tokens, cap_hit)"""
    S = {}
    for r in recs:
        task = tasks_by_id[r["task_id"]]
        if r["arm"] == "V":
            for name, v in vote_runs(r, task, ks, prompt_per_sample).items():
                S.setdefault(name, {}).setdefault(r["task_id"], {})[r["seed"]] = (v["pass"], v["tokens"], v["cap_hit"])
        else:
            S.setdefault(r["arm"], {}).setdefault(r["task_id"], {})[r["seed"]] = (
                bool(r["pass"]), r["realized_tokens"], bool(r["budget_exhausted"]))
    return S


def per_task(S, series, tids, seeds):
    a = np.array([[S[series][t][s][0] for s in seeds] for t in tids], float)
    tok = np.array([[S[series][t][s][1] for s in seeds] for t in tids], float)
    cap = np.array([[S[series][t][s][2] for s in seeds] for t in tids], float)
    return {"pass_run": a.mean(1), "pass3": a.min(1), "pass_at3": a.max(1), "tokens": tok.mean(1), "cap": cap.mean(1)}


def ci(x, idx, lo=2.5, hi=97.5):
    b = x[idx].mean(1)
    return [float(np.percentile(b, lo)), float(np.percentile(b, hi))]


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, run = [0.0] * len(ps), 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - r) * ps[i]))
        adj[i] = run
    return adj


def boot_stats(eff_b, point):
    p = float(min(1.0, 2 * min((eff_b <= 0).mean(), (eff_b >= 0).mean())))
    ci95 = [float(np.percentile(eff_b, 2.5)), float(np.percentile(eff_b, 97.5))]
    ci90 = [float(np.percentile(eff_b, 5)), float(np.percentile(eff_b, 95))]
    return {"effect": float(point), "ci95": ci95, "ci90": ci90, "p": p,
            "equivalent_pm05": bool(ci90[0] > -MARGIN and ci90[1] < MARGIN)}


def matched(P, V, vnames, metric, idx=None):
    """Spend-matched vote value (mean over tasks). idx=None -> full sample, else (B,T) resamples."""
    take = (lambda x: x[None, :]) if idx is None else (lambda x: x[idx])
    sP = take(P["tokens"]).mean(1)
    sk = np.stack([take(V[n]["tokens"]).mean(1) for n in vnames], 1)          # (B,K)
    yk = np.stack([take(V[n][metric]).mean(1) for n in vnames], 1)
    out, flag = np.empty(len(sP)), np.zeros(len(sP), bool)
    for b in range(len(sP)):
        s, x = sP[b], sk[b]
        if s <= x[0]:
            out[b], flag[b] = yk[b, 0], s < x[0]
        elif s >= x[-1]:
            out[b], flag[b] = yk[b, -1], s > x[-1]
        else:
            j = int(np.searchsorted(x, s)) - 1
            w = (s - x[j]) / (x[j + 1] - x[j])
            out[b] = (1 - w) * yk[b, j] + w * yk[b, j + 1]
    return out, flag


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", required=True)
    ap.add_argument("--family", default=None)
    ap.add_argument("--results-dir", default=str(HERE / "results"))
    ap.add_argument("--boot", type=int, default=B_N)
    ap.add_argument("--prompt-per-sample", action="store_true", help="sensitivity: vote prompt counted once per sample")
    args = ap.parse_args(argv)
    recs = load(args.experiment, Path(args.results_dir))
    fam = args.family or recs[0]["family"]
    man = json.loads((HERE.parent / R7_CONFIG["manifests"][fam]).read_text(encoding="utf-8"))
    tasks_by_id = {t["task_id"]: t for t in man["tasks"]}
    ks = R7_CONFIG["vote_k"][fam]
    seeds = R7_CONFIG["seeds"]
    S = table(recs, tasks_by_id, ks, args.prompt_per_sample)
    a_source = "A arm"
    if "A" not in S and "V1" in S:  # M1 (config v2): no separate A arm; A := V1, the first sample of the V call
        S["A"], a_source = S["V1"], "V1 (first sample of the V call)"
    series = [s for s in ["A", "B", "C", "D", "T0", "S5", "Bb"] + [f"V{k}" for k in ks] if s in S]
    # tasks complete (3 seeds) in every series -> common paired set
    tids = sorted(set.intersection(*[{t for t, d in S[s].items() if all(x in d for x in seeds)} for s in series]))
    incomplete = {s: len(S[s]) - len(tids) for s in series if len(S[s]) != len(tids)}
    T = len(tids)
    rng = np.random.default_rng(SEED)
    idx = rng.integers(0, T, size=(args.boot, T))
    D = {s: per_task(S, s, tids, seeds) for s in series}

    curve = {}
    for s in series:
        d = D[s]
        curve[s] = {"tokens": float(d["tokens"].mean()), "tokens_ci": ci(d["tokens"], idx),
                    **{m: float(d[m].mean()) for m in ("pass_run", "pass3", "pass_at3")},
                    **{m + "_ci": ci(d[m], idx) for m in ("pass_run", "pass3", "pass_at3")},
                    "cap_hit_rate": float(d["cap"].mean())}

    vnames = [f"V{k}" for k in ks if f"V{k}" in D]
    V = {n: D[n] for n in vnames}
    primary_arms = [a for a in (["B", "C", "D"] if fam == "np_calendar" else ["B"]) if a in D]
    prim = []
    for a in primary_arms:
        for m in METRICS:
            mb, fb = matched(D[a], V, vnames, m, idx)
            m0, f0 = matched(D[a], V, vnames, m)
            eff_b = D[a][m][idx].mean(1) - mb
            prim.append({"arm": a, "metric": m, "matched_vote": float(m0[0]), "outside_vote_range": bool(f0[0]),
                         **boot_stats(eff_b, D[a][m].mean() - m0[0])})
    for r, p in zip(prim, holm([r["p"] for r in prim])):
        r["p_holm"] = p

    sec = []
    def paired(x, y, label, m):
        eff_b = D[x][m][idx].mean(1) - D[y][m][idx].mean(1)
        sec.append({"comparison": label, "metric": m, **boot_stats(eff_b, D[x][m].mean() - D[y][m].mean())})
    for x, y in (("T0", "A"), ("S5", "A"), ("Bb", "B")):
        if x in D and y in D:
            for m in METRICS:
                paired(x, y, f"{x}-{y}", m)
    if "Bb" in D and vnames:
        for m in METRICS:
            mb, _ = matched(D["Bb"], V, vnames, m, idx)
            m0, _ = matched(D["Bb"], V, vnames, m)
            sec.append({"comparison": "Bb-vote(matched)", "metric": m,
                        **boot_stats(D["Bb"][m][idx].mean(1) - mb, D["Bb"][m].mean() - m0[0])})
    for r, p in zip(sec, holm([r["p"] for r in sec])):
        r["p_holm"] = p

    out = {"experiment": args.experiment, "family": fam, "A_source": a_source, "n_tasks_paired": T, "incomplete_tasks": incomplete,
           "bootstrap": {"n": args.boot, "seed": SEED, "unit": "task"}, "margin": MARGIN,
           "curve": curve, "primary": prim, "secondary": sec}
    (Path(args.results_dir) / f"analysis_{args.experiment}{'_promptk' if args.prompt_per_sample else ''}.json").write_text(json.dumps(out, indent=1))
    print(f"{args.experiment} {fam}: {T} paired tasks; incomplete {incomplete or 'none'}; A = {a_source}")
    print(f"{'series':6s} {'tokens':>8s} {'pass/run':>9s} {'pass^3':>7s} {'pass@3':>7s} {'cap':>5s}")
    for s, c in curve.items():
        print(f"{s:6s} {c['tokens']:8.0f} {c['pass_run']:9.3f} {c['pass3']:7.3f} {c['pass_at3']:7.3f} {c['cap_hit_rate']:5.2f}")
    for title, rows in (("PRIMARY (P - spend-matched vote)", prim), ("SECONDARY", sec)):
        print(title)
        for r in rows:
            lab = r.get("arm") or r["comparison"]
            print(f"  {lab:18s} {r['metric']:8s} {r['effect']:+.3f} 95%[{r['ci95'][0]:+.3f},{r['ci95'][1]:+.3f}] "
                  f"p_holm={r['p_holm']:.3f} equiv±.05={r['equivalent_pm05']}")


if __name__ == "__main__":
    main()
