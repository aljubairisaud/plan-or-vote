"""run_grid.py — P5 scaled-grid runner (RTAI Week 7). Extends the frozen MVE
runner WITHOUT touching run_mve.py (v1 stays reproducible inside v1_frozen/).

New vs run_mve.py (all predeclared in EXPERIMENT-LOG run 5, 2026-11-05):
  conditions  checker_replan (C): direct answer -> CHECKER -> on FAIL REPLAN,
              at most 2 replan rounds; final SOLUTION line is scored.
              decompose (D): DECOMPOSE (<=3 subtasks) -> EXECUTE_DECOMPOSED.
  family      np_calendar (NATURAL PLAN calendar, vendored @ca76db3), ceilings
              matched per horizon like the MVE calendar family.
  hardening   protocol fingerprint record (config+manifest+prompts sha256)
              written first; resume REFUSES if the fingerprint changed.
              --shuffle runs (task, condition, seed) in a seeded random order.
  budget      per-run matched ceiling (unchanged rule) + global --max-cost-usd.

Usage
  python run_grid.py --dry-run                              # offline pipeline test
  $env:OPENAI_API_KEY="sk-..."; python run_grid.py --experiment-id p5_scaled
  python scorer_v2.py --experiment p5_scaled --manifest tasks_np_calendar_scaled.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import prompts
from run_mve import (  # noqa: E402  (frozen v1 machinery, reused as-is)
    EXIT_BAD_MANIFEST, EXIT_NO_KEY, OpenAIModel, StubModel, append_record,
    extract_solution, load_manifest, majority_vote, tok_cost_usd, utc_now,
    estimate_tokens,
)

GRID_CONFIG = {
    "config_version": "grid-config-v3",
    "frozen_date": "2026-11-08",
    # v1->v2 (2026-11-05): max_tokens 600 -> 1200 (pilot parseability gate failure).
    # v2->v3 (2026-11-08, run 8): checker verdict rule fixed — the live checker ends
    # its reply with PASS/FAIL after a markdown header, so reading the FIRST token
    # never saw FAIL and C executed 0 replans in 405/405 runs. New rule (predeclared):
    # verdict = LAST explicit standalone PASS/FAIL token; no verdict -> FAIL.
    # C re-runs under p5_grid_c2; A/B/D/E kept from p5_grid.
    "model_default": "gpt-4o-mini-2024-07-18",
    "temperature": 0.7,
    "top_p": 1.0,
    "max_tokens": 1200,
    "seeds": [101, 102, 103],
    "n_spend_matched_samples": 2,
    "price_per_mtok_usd": {"input": 0.15, "output": 0.60},
    "ceilings": {
        "calendar": {"short": 6000, "medium": 8000, "long": 10000},
        "meeting": {"short": 8000, "medium": 12000, "long": 16000},
        "np_calendar": {"short": 6000, "medium": 8000, "long": 10000},
    },
    "conditions": [
        "direct", "plan_then_act", "checker_replan", "decompose",
        "direct_spend_matched",
    ],
    "default_manifest": "tasks_np_calendar_scaled.json",
    "max_replans": 2,
}
CONDITION_ROLE = {
    "direct": "baseline (A)",
    "plan_then_act": "planning condition (B)",
    "checker_replan": "verify-and-replan condition (C)",
    "decompose": "hierarchical decomposition condition (D)",
    "direct_spend_matched": "diagnostic spend-matched control (E)",
}
CONDITION_LETTER = {"direct": "A", "plan_then_act": "B", "checker_replan": "C",
                    "decompose": "D", "direct_spend_matched": "E"}


def protocol_fingerprint(cfg: dict, manifest: dict) -> str:
    blob = json.dumps(
        {
            "config": {k: cfg[k] for k in ("config_version", "model_default",
                                            "temperature", "top_p", "max_tokens",
                                            "seeds", "n_spend_matched_samples",
                                            "ceilings", "conditions", "max_replans")},
            "manifest_version": manifest["manifest_version"],
            "n_tasks": len(manifest["tasks"]),
            "prompts_sha": prompts.templates_sha256(),
        }, sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()


def checker_says_fail(checker_text: str) -> bool:
    """Predeclared v3 reading (run 8): the verdict is the LAST explicit
    standalone PASS/FAIL token anywhere in the checker reply (live replies end
    with it after a markdown header). A reply with no explicit verdict counts
    as FAIL — conservative, triggers the repair arm."""
    tokens = [m.group(0) for m in re.finditer(r"(?i)\b(?:pass|fail)(?:ed)?\b", checker_text or "")]
    if not tokens:
        return True
    return tokens[-1].lower().startswith("fail")


def run_one(model, task: dict, condition: str, seed: int, cfg: dict) -> dict:
    """One (task, condition, seed) run under the matched ceiling. Mirrors
    run_mve.run_one for A/B/E; adds C and D."""
    ceiling = cfg["ceilings"][task["family"]][task["horizon"]]
    calls: list[dict] = []
    samples: list[str] = []
    cumulative = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    cost_usd = 0.0
    exhausted = False
    replans_used = 0

    def do_call(messages, kind: str, call_seed: int) -> dict | None:
        nonlocal cost_usd, exhausted
        prompt_text = "\n".join(m["content"] for m in messages)
        projected = (cumulative["total_tokens"] + estimate_tokens(prompt_text)
                     + cfg["max_tokens"])
        if projected > ceiling:
            exhausted = True
            return None
        t0 = time.time()
        out = model.complete(messages, call_seed, cfg["max_tokens"])
        latency = round(time.time() - t0, 3)
        c = tok_cost_usd(out["usage"], cfg["price_per_mtok_usd"])
        cumulative["prompt_tokens"] += out["usage"].get("prompt_tokens", 0)
        cumulative["completion_tokens"] += out["usage"].get("completion_tokens", 0)
        cumulative["total_tokens"] += out["usage"].get("total_tokens") or (
            out["usage"].get("prompt_tokens", 0)
            + out["usage"].get("completion_tokens", 0))
        cost_usd += c
        calls.append({
            "call_index": len(calls) + 1, "kind": kind, "messages": messages,
            "output": out["text"], "usage": out["usage"],
            "cost_usd": round(c, 8), "latency_s": latency,
            "finish_reason": out["finish_reason"],
            "system_fingerprint": out["system_fingerprint"],
            "seed": call_seed, "cumulative_tokens": cumulative["total_tokens"],
        })
        return out

    vote_tie = None
    if condition in ("direct", "direct_spend_matched"):
        n = cfg["n_spend_matched_samples"] if condition == "direct_spend_matched" else 1
        for s in range(n):
            call_seed = seed * 10 + s if n > 1 else seed
            out = do_call([{"role": "user",
                            "content": prompts.render_direct_prompt(task)}],
                          "answer" if n == 1 else f"vote_sample_{s + 1}", call_seed)
            if out is None:
                break
            samples.append(extract_solution(out["text"]))
        if n == 1:
            extracted = samples[0] if samples else ""
        else:
            extracted, vote_tie = majority_vote(samples)
    elif condition == "plan_then_act":
        msgs = [{"role": "user", "content": prompts.render_plan_prompt(task)}]
        out1 = do_call(msgs, "plan", seed)
        if out1 is not None:
            msgs = msgs + [{"role": "assistant", "content": out1["text"]},
                           {"role": "user", "content": prompts.EXECUTION_INSTRUCTION}]
            out2 = do_call(msgs, "execute", seed)
            if out2 is not None:
                samples.append(extract_solution(out2["text"]))
        extracted = samples[0] if samples else ""
    elif condition == "decompose":
        msgs = [{"role": "user",
                 "content": prompts.render_task(task) + "\n\n"
                            + prompts.DECOMPOSE_INSTRUCTION}]
        out1 = do_call(msgs, "decompose", seed)
        if out1 is not None:
            msgs = msgs + [{"role": "assistant", "content": out1["text"]},
                           {"role": "user",
                            "content": prompts.EXECUTE_DECOMPOSED_INSTRUCTION}]
            out2 = do_call(msgs, "execute_decomposed", seed)
            if out2 is not None:
                samples.append(extract_solution(out2["text"]))
        extracted = samples[0] if samples else ""
    elif condition == "checker_replan":
        extracted = ""
        msgs = [{"role": "user", "content": prompts.render_direct_prompt(task)}]
        out = do_call(msgs, "answer", seed)
        answer_text = out["text"] if out is not None else ""
        extracted = extract_solution(answer_text)
        rounds = 0
        while (out is not None and rounds <= cfg["max_replans"]
               and not exhausted):
            chk_msgs = msgs + [{"role": "assistant", "content": answer_text},
                               {"role": "user", "content": prompts.CHECKER_INSTRUCTION}]
            chk = do_call(chk_msgs, "check", seed)
            if chk is None:
                break
            if not checker_says_fail(chk["text"]):
                break  # PASS -> keep current answer
            rounds += 1
            replans_used = rounds
            rep_msgs = msgs + [{"role": "assistant", "content": answer_text},
                               {"role": "assistant", "content": "CHECK: " + chk["text"]},
                               {"role": "user", "content": prompts.REPLAN_INSTRUCTION}]
            rep = do_call(rep_msgs, "replan", seed)
            if rep is None:
                break
            answer_text = rep["text"]
            new_extracted = extract_solution(answer_text)
            if new_extracted:
                extracted = new_extracted
        samples.append(extracted)
    else:
        raise ValueError(f"unknown condition: {condition}")

    raw_output = "\n--\n".join(c["output"] for c in calls)
    return {
        "experiment_id": None,
        "mode": model.mode,
        "task_id": task["task_id"],
        "family": task["family"],
        "horizon": task["horizon"],
        "floor_check_gate_task": bool(task.get("floor_check_gate", False)),
        "condition": condition,
        "condition_role": CONDITION_ROLE[condition],
        "condition_letter": CONDITION_LETTER[condition],
        "model": model.model_id,
        "params": {"temperature": cfg["temperature"], "top_p": cfg["top_p"],
                   "max_tokens": cfg["max_tokens"]},
        "seed": seed,
        "replans_used": replans_used if condition == "checker_replan" else None,
        "prompt_version": prompts.PROMPT_VERSION,
        "templates_sha256": prompts.templates_sha256(),
        "manifest_version": cfg["manifest_version"],
        "ceiling_tokens": ceiling,
        "raw_output": raw_output,
        "extracted_answer": extracted,
        "vote_samples": samples if condition == "direct_spend_matched" else None,
        "vote_tie": vote_tie if condition == "direct_spend_matched" else None,
        "usage": {"prompt_tokens": cumulative["prompt_tokens"],
                  "completion_tokens": cumulative["completion_tokens"],
                  "total_tokens": cumulative["total_tokens"],
                  "by_call": [c["usage"] for c in calls]},
        "realized_tokens": cumulative["total_tokens"],
        "realized_cost_usd": round(cost_usd, 8),
        "budget_exhausted": exhausted,
        "n_calls": len(calls),
        "calls": calls,
        "timestamp": utc_now(),
    }


class GridStub(StubModel):
    """StubModel + C/D message awareness for offline dry-runs."""

    def complete(self, messages, seed: int, max_tokens: int) -> dict:
        last = messages[-1]["content"]
        if "checklist" in last and "PASS or FAIL" in last:
            out = {"text": "FAIL - the proposed start time conflicts with an "
                           "existing meeting for one participant.",
                   "usage": {"prompt_tokens": 1, "completion_tokens": 1,
                             "total_tokens": 2},
                   "finish_reason": "stop", "system_fingerprint": "stub-offline"}
            return out
        if "decompose" in prompts.DECOMPOSE_INSTRUCTION and last == prompts.DECOMPOSE_INSTRUCTION:
            out = {"text": "1. List each participant's busy blocks.\n"
                           "2. Intersect free windows.\n"
                           "3. Apply duration and preferences.",
                   "usage": {"prompt_tokens": 1, "completion_tokens": 1,
                             "total_tokens": 2},
                   "finish_reason": "stop", "system_fingerprint": "stub-offline"}
            return out
        return super().complete(messages, seed, max_tokens)


def read_existing(jsonl_path: Path):
    done, cost = set(), 0.0
    if jsonl_path.exists():
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            done.add((rec["task_id"], rec["condition"], rec["seed"]))
            cost += rec.get("realized_cost_usd", 0.0)
    return done, cost


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="P5 scaled-grid runner")
    ap.add_argument("--manifest", default=GRID_CONFIG["default_manifest"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--experiment-id", default=None)
    ap.add_argument("--model", default=GRID_CONFIG["model_default"])
    ap.add_argument("--conditions", default=",".join(GRID_CONFIG["conditions"]))
    ap.add_argument("--runs", type=int, default=3, choices=[1, 2, 3])
    ap.add_argument("--max-cost-usd", type=float, default=3.0)
    ap.add_argument("--results-dir", default=str(BASE_DIR / "results"))
    ap.add_argument("--shuffle", action="store_true",
                    help="seeded run-order shuffle (anti-drift)")
    args = ap.parse_args(argv)

    manifest = load_manifest(BASE_DIR / args.manifest)
    cfg = dict(GRID_CONFIG)
    cfg["manifest_version"] = manifest["manifest_version"]
    cfg["manifest_frozen_date"] = manifest["frozen_date"]

    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    bad = [c for c in conditions if c not in GRID_CONFIG["conditions"]]
    if bad:
        print(f"Unknown condition(s): {bad}. Valid: {GRID_CONFIG['conditions']}")
        return EXIT_BAD_MANIFEST
    seeds = cfg["seeds"][: args.runs]

    exp_id = args.experiment_id or (
        f"{'dryrun_grid' if args.dry_run else 'p5_grid'}_"
        f"{utc_now().strftime('%Y%m%d_%H%M%S')}")
    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = results_dir / f"experiment_{exp_id}.jsonl"

    fingerprint = protocol_fingerprint(cfg, manifest)
    done, spent = read_existing(jsonl_path)
    sidecar = jsonl_path.with_suffix(".protocol.json")
    if sidecar.exists():
        old_fp = json.loads(sidecar.read_text(encoding="utf-8"))["protocol_sha256"]
        if old_fp != fingerprint:
            print("PROTOCOL MISMATCH: results exist under a different fingerprint; "
                  f"refusing to resume.\n  old={old_fp[:16]} new={fingerprint[:16]}\n"
                  "Start a new --experiment-id (and log the change first).")
            return EXIT_BAD_MANIFEST
    else:
        sidecar.write_text(json.dumps({
            "protocol_sha256": fingerprint,
            "config_version": cfg["config_version"],
            "manifest_version": manifest["manifest_version"],
            "prompts_sha256": prompts.templates_sha256(),
            "recorded": utc_now()}, indent=1), encoding="utf-8")

    model = GridStub(args.model) if args.dry_run else OpenAIModel(args.model)
    if not args.dry_run and model.__class__ is OpenAIModel:
        try:
            model = OpenAIModel(args.model)
        except SystemExit as exc:
            print(exc)
            return EXIT_NO_KEY

    plan = [(t, c, s) for t in manifest["tasks"] for c in conditions for s in seeds]
    todo = [p for p in plan if (p[0]["task_id"], p[1], p[2]) not in done]
    if args.shuffle:
        random.Random(682).shuffle(todo)

    print(f"experiment_id : {exp_id}")
    print(f"mode          : {model.mode}   model: {model.model_id}")
    print(f"manifest      : {args.manifest} (v{manifest['manifest_version']})")
    print(f"prompts       : {prompts.PROMPT_VERSION}")
    print(f"protocol sha  : {fingerprint[:16]}")
    print(f"conditions    : {conditions}   seeds: {seeds}")
    print(f"cost guard    : ${args.max_cost_usd:.2f} (spent ${spent:.4f})")
    print(f"output        : {jsonl_path}")
    print(f"todo          : {len(todo)}/{len(plan)} runs"
          + ("  [shuffled]" if args.shuffle else ""))
    if not todo:
        print("Nothing to do.")
        return 0

    written = 0
    t0 = time.time()
    for task, condition, seed in todo:
        if spent > args.max_cost_usd:
            print(f"\nCOST GUARD: ${spent:.4f} > ${args.max_cost_usd:.2f} -> stop. "
                  "Resume only after an EXPERIMENT-LOG entry.")
            return 3
        record = run_one(model, task, condition, seed, cfg)
        record["experiment_id"] = exp_id
        append_record(jsonl_path, record)
        written += 1
        spent += record["realized_cost_usd"]
        if written % 50 == 0 or written == len(todo):
            rate = written / max(time.time() - t0, 1e-6)
            print(f"[{written}/{len(todo)}] last={task['task_id']} {condition} "
                  f"seed={seed} ${record['realized_cost_usd']:.5f} "
                  f"total=${spent:.4f} ({rate:.1f} runs/s)")
    print(f"\nDONE: {written} runs, total ${spent:.4f} -> {jsonl_path}")
    print(f"Score: python scorer_v2.py --experiment {exp_id} "
          f"--manifest {args.manifest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
