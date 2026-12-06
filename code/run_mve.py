"""run_mve.py — P4 MVE experiment runner (RTAI Week 5).

Runs the frozen calendar/meeting task manifest under matched-budget
conditions with gpt-4o-mini, logging every run incrementally to an
append-only JSONL file so a crash loses nothing (resume = re-run the same
command with the same --experiment-id).

Conditions
  direct                (A) baseline: 1 call, benchmark-style direct answer
  plan_then_act         (B) planning condition: plan call + execute call
  direct_spend_matched  (E) DIAGNOSTIC control (Week-4 required action 2):
                        direct wording, n samples per run, majority vote --
                        separates planning structure from extra inference spend

Budget: one MATCHED TOKEN CEILING C per (family, horizon) cell, identical for
every condition; realized tokens/cost are logged per call and per run so the
ceiling-vs-realized-spend distinction (required action 1) stays explicit.

No API key is needed for --dry-run (deterministic stub model, zero network).

Usage
  .venv python run_mve.py --dry-run                       # pipeline test
  $env:OPENAI_API_KEY = "sk-..."                           # PowerShell
  .venv python run_mve.py --experiment-id mve_main         # real run
  .venv python scorer.py --experiment mve_main             # score + metrics
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import prompts  # noqa: E402  (frozen templates, prompts-v1)

# ---------------------------------------------------------------------------
# Frozen configuration (Week-4 required action 4: freeze ceiling calibration
# before the main experiment). Recalibration only via EXPERIMENT-LOG.md entry.
# ---------------------------------------------------------------------------

FROZEN_CONFIG = {
    "config_version": "mve-config-v1",
    "frozen_date": "2026-10-03",
    "model_default": "gpt-4o-mini-2024-07-18",
    "temperature": 0.7,
    "top_p": 1.0,
    "max_tokens": 600,
    "seeds": [101, 102, 103],
    "n_spend_matched_samples": 2,
    "price_per_mtok_usd": {"input": 0.15, "output": 0.60},
    # Matched per-condition token ceiling C per (family, horizon).
    "ceilings": {
        "calendar": {"short": 6000, "medium": 8000, "long": 10000},
        "meeting": {"short": 8000, "medium": 12000, "long": 16000},
    },
    "conditions": ["direct", "plan_then_act", "direct_spend_matched"],
    "default_manifest": "tasks_calendar.json",
}

SOLUTION_MARKER = "SOLUTION:"
DEFAULT_MAX_COST_USD = 10.0
EXIT_OK, EXIT_NO_KEY, EXIT_COST_STOP, EXIT_BAD_MANIFEST = 0, 2, 3, 4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def tok_cost_usd(usage: dict, price: dict) -> float:
    return (
        usage.get("prompt_tokens", 0) / 1e6 * price["input"]
        + usage.get("completion_tokens", 0) / 1e6 * price["output"]
    )


def extract_solution(text: str) -> str:
    """Score only the text after the LAST 'SOLUTION:' marker (frozen rule)."""
    if SOLUTION_MARKER in text:
        return text.rsplit(SOLUTION_MARKER, 1)[1].strip()
    return ""


def majority_vote(answers: list[str]):
    """Phase-7 repair (predeclared 2026-10-19, EXPERIMENT-LOG run 4).

    Old behavior: first-max plurality — with 2 samples that always selects
    sample 1 (the audit's 42/42 finding). New predeclared rule:
      1. canonicalize every answer through the scorer-v2 family parser
         (parse_items -> canonical) so surface-format differences don't split
         votes;
      2. plurality vote over non-empty canonical answers;
      3. tie or all-distinct -> lowest sample index among the tied top
         (logged as 'vote_tie' by the caller);
      4. empty answers do not vote.
    Returns (winning_original_answer, was_tie).
    """
    from scorer_v2 import canonical, parse_items

    pairs = [(a, canonical(parse_items(a))) for a in answers]
    pairs = [(a, c) for a, c in pairs if c]
    if not pairs:
        return "", False
    counts = {}
    for _, c in pairs:
        counts[c] = counts.get(c, 0) + 1
    top = max(counts.values())
    winners = {c for c, n in counts.items() if n == top}
    tie = len(winners) > 1
    # lowest ORIGINAL sample index whose canonical is a top winner
    for a, c in pairs:
        if c in winners:
            return a, tie
    return pairs[0][0], tie


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class StubModel:
    """Deterministic offline model for --dry-run. Echoes one of three fixed
    candidate slots chosen by a stable hash of (prompt, seed) so results are
    reproducible and produce a realistic pass/fail mix WITHOUT any network."""

    mode = "dry_run"
    CANDIDATES = (
        "Monday 10:00 to 11:00",
        "Tuesday 14:00 to 15:00",
        "Wednesday 09:00 to 10:00",
    )

    def __init__(self, model_id: str):
        self.model_id = model_id

    @staticmethod
    def _stable_hash(s: str) -> int:
        return int(hashlib.md5(s.encode("utf-8")).hexdigest()[:8], 16)

    def complete(self, messages, seed: int, max_tokens: int) -> dict:
        key = messages[0]["content"] + f"|{seed}|{len(messages)}"
        slot = self.CANDIDATES[self._stable_hash(key) % len(self.CANDIDATES)]
        plan = (
            "1. List each person's busy blocks and availability windows.\n"
            "2. Intersect free time across required attendees.\n"
            "3. Apply duration, room and ordering constraints.\n"
            "4. Pick the earliest valid slot and verify it violates nothing.\n"
            "(Plan only - final answer withheld.)"
        )
        last = messages[-1]["content"]
        if "numbered plan" in last and "Do not give the final answer" in last:
            text = plan
        elif len(messages) >= 3:  # execution call after the plan reply
            text = (
                "Following my plan: intersect availability, apply duration "
                f"and ordering constraints; the unique valid slot is:\nSOLUTION: {slot}"
            )
        else:
            text = (
                "Intersecting the given availability and applying the "
                f"constraints, the earliest valid slot is:\nSOLUTION: {slot}"
            )
        usage = {
            "prompt_tokens": sum(estimate_tokens(m["content"]) for m in messages),
            "completion_tokens": estimate_tokens(text),
        }
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        return {
            "text": text,
            "usage": usage,
            "finish_reason": "stop",
            "system_fingerprint": "stub-offline",
        }


class OpenAIModel:
    """Thin wrapper over the OpenAI Chat Completions API (lazy import)."""

    mode = "live"

    def __init__(self, model_id: str):
        try:
            from openai import OpenAI  # noqa: F401
        except ImportError as exc:
            raise SystemExit(
                "The openai package is not installed in this venv. Run:\n"
                "  <project> "
                "-m pip install openai"
            ) from exc
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise SystemExit(
                "OPENAI_API_KEY is not set. PowerShell:\n"
                '  $env:OPENAI_API_KEY = "sk-..."\n'
                "bash:\n  export OPENAI_API_KEY=sk-..."
            )
        self.client = OpenAI(api_key=api_key)
        self.model_id = model_id

    def complete(self, messages, seed: int, max_tokens: int) -> dict:
        resp = self.client.chat.completions.create(
            model=self.model_id,
            messages=messages,
            temperature=FROZEN_CONFIG["temperature"],
            top_p=FROZEN_CONFIG["top_p"],
            max_tokens=max_tokens,
            seed=seed,  # best-effort determinism where the API supports it
            n=1,
        )
        u = resp.usage
        usage = {
            "prompt_tokens": getattr(u, "prompt_tokens", 0),
            "completion_tokens": getattr(u, "completion_tokens", 0),
            "total_tokens": getattr(u, "total_tokens", 0),
        }
        choice = resp.choices[0]
        return {
            "text": choice.message.content or "",
            "usage": usage,
            "finish_reason": choice.finish_reason,
            "system_fingerprint": getattr(resp, "system_fingerprint", None),
        }


# ---------------------------------------------------------------------------
# Experiment execution
# ---------------------------------------------------------------------------


class CostGuardExceeded(Exception):
    pass


class BudgetExhausted(Exception):
    pass


def load_manifest(path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not manifest.get("frozen"):
        sys.exit(EXIT_BAD_MANIFEST)
    tasks = manifest.get("tasks", [])
    ids = [t["task_id"] for t in tasks]
    if len(ids) != len(set(ids)):
        sys.exit(EXIT_BAD_MANIFEST)
    for t in tasks:
        if not t.get("evaluation_checklist"):
            sys.exit(EXIT_BAD_MANIFEST)
    manifest["tasks"] = tasks
    return manifest


def run_one(model, task: dict, condition: str, seed: int, cfg: dict) -> dict:
    """Execute one (task, condition, seed) run; returns one JSONL record."""
    ceiling = cfg["ceilings"][task["family"]][task["horizon"]]
    calls: list[dict] = []
    samples: list[str] = []
    cumulative = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    cost_usd = 0.0
    exhausted = False

    def do_call(messages, kind: str, call_seed: int) -> dict | None:
        nonlocal cost_usd, exhausted
        prompt_text = "\n".join(m["content"] for m in messages)
        projected = (
            cumulative["total_tokens"]
            + estimate_tokens(prompt_text)
            + cfg["max_tokens"]
        )
        if projected > ceiling:  # matched-ceiling enforcement
            exhausted = True
            return None
        t0 = time.time()
        out = model.complete(messages, call_seed, cfg["max_tokens"])
        latency = round(time.time() - t0, 3)
        c = tok_cost_usd(out["usage"], cfg["price_per_mtok_usd"])
        cumulative["prompt_tokens"] += out["usage"].get("prompt_tokens", 0)
        cumulative["completion_tokens"] += out["usage"].get("completion_tokens", 0)
        cumulative["total_tokens"] += out["usage"].get("total_tokens", 0) or (
            out["usage"].get("prompt_tokens", 0) + out["usage"].get("completion_tokens", 0)
        )
        cost_usd += c
        calls.append(
            {
                "call_index": len(calls) + 1,
                "kind": kind,
                "messages": messages,
                "output": out["text"],
                "usage": out["usage"],
                "cost_usd": round(c, 8),
                "latency_s": latency,
                "finish_reason": out["finish_reason"],
                "system_fingerprint": out["system_fingerprint"],
                "seed": call_seed,
                "cumulative_tokens": cumulative["total_tokens"],
            }
        )
        return out

    try:
        if condition in ("direct", "direct_spend_matched"):
            n = (
                cfg["n_spend_matched_samples"]
                if condition == "direct_spend_matched"
                else 1
            )
            for s in range(n):
                call_seed = seed * 10 + s if n > 1 else seed
                msgs = [{"role": "user", "content": prompts.render_direct_prompt(task)}]
                out = do_call(
                    msgs, "answer" if n == 1 else f"vote_sample_{s + 1}", call_seed
                )
                if out is None:
                    break
                samples.append(extract_solution(out["text"]))
            vote_tie = None
            if n == 1:
                extracted = samples[0] if samples else ""
            else:
                extracted, vote_tie = majority_vote(samples)
        elif condition == "plan_then_act":
            msgs = [{"role": "user", "content": prompts.render_plan_prompt(task)}]
            out1 = do_call(msgs, "plan", seed)
            if out1 is not None:
                msgs = msgs + [
                    {"role": "assistant", "content": out1["text"]},
                    {"role": "user", "content": prompts.EXECUTION_INSTRUCTION},
                ]
                out2 = do_call(msgs, "execute", seed)
                if out2 is not None:
                    samples.append(extract_solution(out2["text"]))
            extracted = samples[0] if samples else ""
        else:
            raise ValueError(f"unknown condition: {condition}")
    except CostGuardExceeded:
        raise

    raw_output = "\n--\n".join(c["output"] for c in calls)
    return {
        "experiment_id": None,  # filled by caller
        "mode": model.mode,
        "task_id": task["task_id"],
        "family": task["family"],
        "horizon": task["horizon"],
        "floor_check_gate_task": bool(task.get("floor_check_gate", False)),
        "condition": condition,
        "condition_role": {
            "direct": "baseline (A)",
            "plan_then_act": "planning condition (B)",
            "direct_spend_matched": "diagnostic spend-matched control (E)",
        }[condition],
        "model": model.model_id,
        "params": {
            "temperature": cfg["temperature"],
            "top_p": cfg["top_p"],
            "max_tokens": cfg["max_tokens"],
        },
        "seed": seed,
        "prompt_version": prompts.PROMPT_VERSION,
        "templates_sha256": prompts.templates_sha256(),
        "manifest_version": cfg["manifest_version"],
        "ceiling_tokens": ceiling,
        "raw_output": raw_output,
        "extracted_answer": extracted,
        "vote_samples": samples if condition == "direct_spend_matched" else None,
        "vote_tie": vote_tie if condition == "direct_spend_matched" else None,
        "usage": {
            "prompt_tokens": cumulative["prompt_tokens"],
            "completion_tokens": cumulative["completion_tokens"],
            "total_tokens": cumulative["total_tokens"],
            "by_call": [c["usage"] for c in calls],
        },
        "realized_tokens": cumulative["total_tokens"],
        "realized_cost_usd": round(cost_usd, 8),
        "budget_exhausted": exhausted,
        "n_calls": len(calls),
        "calls": calls,
        "timestamp": utc_now(),
    }


# ---------------------------------------------------------------------------


def read_existing(jsonl_path: Path) -> tuple[set, float]:
    """Resume support: done (task, condition, seed) triples + cost so far."""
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


def append_record(jsonl_path: Path, record: dict) -> None:
    with jsonl_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="P4 MVE runner (frozen protocol)")
    ap.add_argument("--manifest", default=FROZEN_CONFIG["default_manifest"])
    ap.add_argument("--dry-run", action="store_true",
                    help="use the deterministic offline stub model (no API key, no network)")
    ap.add_argument("--experiment-id", default=None)
    ap.add_argument("--model", default=FROZEN_CONFIG["model_default"])
    ap.add_argument("--conditions", default=",".join(FROZEN_CONFIG["conditions"]))
    ap.add_argument("--runs", type=int, default=3, choices=[1, 2, 3])
    ap.add_argument("--max-cost-usd", type=float, default=DEFAULT_MAX_COST_USD,
                    help="hard stop after this much realized cost (default 10)")
    ap.add_argument("--results-dir", default=str(BASE_DIR / "results"))
    args = ap.parse_args(argv)

    manifest_path = BASE_DIR / args.manifest
    manifest = load_manifest(manifest_path)
    cfg = dict(FROZEN_CONFIG)
    cfg["manifest_version"] = manifest["manifest_version"]
    cfg["manifest_frozen_date"] = manifest["frozen_date"]

    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    bad = [c for c in conditions if c not in FROZEN_CONFIG["conditions"]]
    if bad:
        print(f"Unknown condition(s): {bad}. Valid: {FROZEN_CONFIG['conditions']}")
        return EXIT_BAD_MANIFEST
    seeds = cfg["seeds"][: args.runs]

    exp_id = args.experiment_id or (
        f"{'dryrun' if args.dry_run else 'mve'}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    )
    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = results_dir / f"experiment_{exp_id}.jsonl"

    if args.dry_run:
        model = StubModel(args.model)
    else:
        try:
            model = OpenAIModel(args.model)
        except SystemExit as exc:
            print(exc)
            return EXIT_NO_KEY

    done, spent = read_existing(jsonl_path)
    n_planned = (
        len(manifest["tasks"]) * len(conditions) * len(seeds) - len(done)
    )
    print(f"experiment_id : {exp_id}")
    print(f"mode          : {model.mode}   model: {model.model_id}")
    print(f"manifest      : {manifest_path.name} "
          f"(v{manifest['manifest_version']}, frozen {manifest['frozen_date']})")
    print(f"prompts       : {prompts.PROMPT_VERSION} "
          f"sha256={prompts.templates_sha256()[:12]}")
    print(f"conditions    : {conditions}   seeds: {seeds}")
    print(f"cost guard    : ${args.max_cost_usd:.2f} "
          f"(already spent ${spent:.4f})")
    print(f"output        : {jsonl_path}")
    print(f"todo          : {n_planned} run(s) ({len(done)} already done, resumed)")
    if n_planned == 0:
        print("Nothing to do: all runs already recorded for this experiment id.")
        return EXIT_OK

    written, skipped = 0, 0
    for task in manifest["tasks"]:
        for condition in conditions:
            for seed in seeds:
                if (task["task_id"], condition, seed) in done:
                    skipped += 1
                    continue
                if spent > args.max_cost_usd:
                    print(
                        f"\nCOST GUARD: realized spend ${spent:.4f} exceeds "
                        f"${args.max_cost_usd:.2f} -> stopping before next run. "
                        f"Records already written are safe; resume with a higher "
                        f"--max-cost-usd only after an EXPERIMENT-LOG entry."
                    )
                    return EXIT_COST_STOP
                record = run_one(model, task, condition, seed, cfg)
                record["experiment_id"] = exp_id
                append_record(jsonl_path, record)
                written += 1
                spent += record["realized_cost_usd"]
                ans = (record["extracted_answer"][:48] + "...") if len(
                    record["extracted_answer"]) > 48 else record["extracted_answer"]
                print(
                    f"[{written + skipped}/{n_planned + skipped}] "
                    f"{task['task_id']:<10} {condition:<20} seed={seed} "
                    f"tokens={record['realized_tokens']:<6} "
                    f"${record['realized_cost_usd']:.6f} "
                    f"exhausted={record['budget_exhausted']} "
                    f"answer='{ans}'"
                )
    print(
        f"\nDONE: {written} run(s) written, {skipped} skipped (already done). "
        f"Total realized cost: ${spent:.4f}"
    )
    print(f"Results file : {jsonl_path}")
    print(f"Score with   : scorer.py --experiment {exp_id}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
