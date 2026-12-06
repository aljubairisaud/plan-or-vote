"""run_r7.py — R7 confirmatory runner (R7_PRESPEC v1.0, 2026-12-04).

Arms (prespec section 4):
  A   direct (prompts-v3)                         T0  A at temperature 0
  B   plan -> execute (prompts-v3)                S5  NATURAL PLAN 5-shot prompt (calendar)
  C   answer -> checker -> replan (<=2, v3 rule)  Bb  blind planner -> executor
  D   decompose -> execute (prompts-v3)           V   one call, n=7 direct samples; V_k (k=1,3,5,7)
                                                      = prefix plurality vote, computed offline
Families: np_calendar (A,B,C,D,V,T0,S5,Bb) and np_meeting (A,B,V,Bb).
Backends: openai (gpt-4o-mini-2024-07-18), qwen (local, r7/qwen_backend.py), stub (--dry-run).

Cap rule (shared ceiling, NOT a spend match): multi-call arms use the run_grid projection
guard (cum + est(prompt) + max_tokens > ceiling -> stop, budget_exhausted). V logs every
sample's own completion tokens; the cap is applied to V_k offline (analyze_r7.py).

Usage
  python r7/run_r7.py --dry-run --family np_calendar --limit 3
  $env:OPENAI_API_KEY=...; python r7/run_r7.py --family np_calendar --experiment-id r7_m1_cal --workers 8
  (WSL) python r7/run_r7.py --backend qwen --family np_calendar --arms A,B,C,D,V --experiment-id r7_m2_cal --workers 8
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(HERE))

import prompts  # noqa: E402  prompts-v3, unchanged
import prompts_r7  # noqa: E402
from meeting_scorer import canonical_meeting, score_meeting  # noqa: E402
from run_grid import checker_says_fail  # noqa: E402
from run_mve import append_record, estimate_tokens, extract_solution, tok_cost_usd  # noqa: E402
from scorer_v2 import canonical, parse_items, score_answer  # noqa: E402

R7_CONFIG = {
    "config_version": "r7-config-v2",
    "frozen_date": "2026-12-04",
    "prespec": "R7_PRESPEC v1.0",
    "model_default": {"openai": "gpt-4o-mini-2024-07-18",
                      "qwen": "unsloth/Qwen2.5-7B-Instruct-bnb-4bit", "vllm": "unsloth/Qwen2.5-7B-Instruct-bnb-4bit",
                      "stub": "stub"},
    "temperature": 0.7, "top_p": 1.0, "max_tokens": 1200,
    # v2 (2026-12-04, cost cuts approved before any call): meeting V uses n=5 on a fixed
    # 500-task subset; M1 (OpenAI) has no separate A arm: A := V1 (first sample of the V call).
    "n_vote": {"np_calendar": 7, "np_meeting": 5},
    "vote_k": {"np_calendar": [1, 3, 5, 7], "np_meeting": [1, 3, 5]}, "max_replans": 2,
    "seeds": [301, 302, 303],
    "price_per_mtok_usd": {"openai": {"input": 0.15, "output": 0.60},
                           "qwen": {"input": 0.0, "output": 0.0}, "vllm": {"input": 0.0, "output": 0.0},
                           "stub": {"input": 0.0, "output": 0.0}},
    "ceilings": {"np_calendar": {"short": 6000, "medium": 8000, "long": 10000},
                 "np_meeting": {"short": 8000, "medium": 12000, "long": 16000}},
    "arms": {"np_calendar": ["A", "B", "C", "D", "V", "T0", "S5", "Bb"],
             "np_meeting": ["A", "B", "V", "Bb"]},
    "arms_m1": {"np_calendar": ["B", "C", "D", "V", "T0", "S5", "Bb"],   # OpenAI: A := V1
                "np_meeting": ["B", "V", "Bb"]},
    "default_subset": {"np_meeting": ("r7/meeting_subset500.json",
                                      "e52452b1f9d58ba86b01b77fd21c0e3aaed80d83afd7eb5de61a4c526644330f")},
    "batch_price_per_mtok_usd": {"input": 0.075, "output": 0.30},
    "arm_temperature": {"T0": 0.0},
    "manifests": {"np_calendar": "tasks_np_calendar_full.json",
                  "np_meeting": "r7/tasks_np_meeting_full.json"},
    "max_cost_usd": 40.0,
}
EXIT_OK, EXIT_COST_STOP, EXIT_BAD = 0, 3, 4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ backends
def normalize_body(body: dict, n: int) -> dict:
    """Chat-completion JSON (live response.model_dump() or a Batch API output body) -> the
    backend-neutral dict run_arm consumes. Per-sample completion tokens: logprobs length (n>1)."""
    u = body.get("usage") or {}
    ch = sorted(body.get("choices") or [], key=lambda c: c.get("index", 0))
    per = ([len((c.get("logprobs") or {}).get("content") or []) if c.get("logprobs") else None for c in ch]
           if n > 1 else [u.get("completion_tokens", 0)])
    return {"texts": [(c.get("message") or {}).get("content") or "" for c in ch],
            "usage": {"prompt_tokens": u.get("prompt_tokens", 0), "completion_tokens": u.get("completion_tokens", 0),
                      "total_tokens": u.get("total_tokens", 0)},
            "sample_completion_tokens": per, "finish": [c.get("finish_reason") for c in ch],
            "id": body.get("id"), "model": body.get("model"), "fingerprint": body.get("system_fingerprint"),
            "retries": 0, "http_error": None}


def error_response(n: int, model_id: str, err: str) -> dict:
    return {"texts": [""] * n, "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "sample_completion_tokens": [0] * n, "finish": ["error"] * n, "id": None,
            "model": model_id, "fingerprint": None, "retries": 5, "http_error": err}


class R7OpenAI:
    """OpenAI chat backend: n samples, exact per-sample completion tokens via logprobs."""
    mode = "live"

    def __init__(self, model_id: str, base_url: str | None = None):
        import os
        from openai import OpenAI
        if base_url:  # local vLLM server (127.0.0.1), same OpenAI chat API; no key needed
            self.client, self.model_id = OpenAI(api_key="local", base_url=base_url, timeout=3600), model_id
            return
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not key:
            raise SystemExit("OPENAI_API_KEY not set (set it in this PowerShell session only)")
        self.client, self.model_id = OpenAI(api_key=key), model_id

    def complete(self, messages, seed, max_tokens, *, n=1, temperature=0.7, meta=None):
        last = None
        for attempt in range(5):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model_id, messages=messages, temperature=temperature,
                    top_p=R7_CONFIG["top_p"], max_tokens=max_tokens, seed=seed, n=n,
                    logprobs=(n > 1))
                return {**normalize_body(resp.model_dump(), n), "retries": attempt}
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {exc}"[:200]
                time.sleep(2 ** attempt)
        return {"texts": [""] * n, "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "sample_completion_tokens": [0] * n, "finish": ["error"] * n, "id": None,
                "model": self.model_id, "fingerprint": None, "retries": 5, "http_error": last}


class R7Stub:
    """Offline deterministic stub. Uses the task's gold (meta) for ~1/3 of samples so the
    dry run exercises both pass and fail paths of every scorer."""
    mode = "dry_run"

    def __init__(self, model_id="stub"):
        self.model_id = model_id

    def complete(self, messages, seed, max_tokens, *, n=1, temperature=0.7, meta=None):
        last = messages[-1]["content"]
        task = meta or {}
        texts = []
        for i in range(n):
            h = int(hashlib.md5(f"{messages[0]['content']}|{seed}|{len(messages)}|{i}".encode()).hexdigest()[:8], 16)
            good = h % 3 == 0
            if "Do not give the final answer yet" in last or "Do not propose" in last:
                t = "1. List constraints.\n2. Intersect windows.\n3. Verify."
            elif "PASS or FAIL" in last:
                t = "Checklist done.\nFAIL" if h % 2 else "Checklist done.\nPASS"
            elif task.get("family") == "np_meeting":
                t = ("SOLUTION: " + " ".join(task["golden_plan"])) if good else "SOLUTION: You start at Nowhere at 9:00AM."
            else:
                g = task.get("gold_items", [{"day": "monday", "start": "09:00", "end": "09:30"}])[0]
                slot = f"{g['day'].capitalize()} {g['start']} to {g['end']}" if good else "Monday 08:00 to 08:30"
                t = f"Here is the proposed time: {slot.replace(' to ', ' - ').replace(' ', ', ', 1)}" \
                    if "SOLUTION: \n" in messages[0]["content"][-20:] or messages[0]["content"].rstrip().endswith("SOLUTION:") \
                    else f"Reasoning...\nSOLUTION: {slot}"
            texts.append(t)
        per = [estimate_tokens(t) for t in texts]
        p = sum(estimate_tokens(m["content"]) for m in messages)
        return {"texts": texts, "usage": {"prompt_tokens": p, "completion_tokens": sum(per), "total_tokens": p + sum(per)},
                "sample_completion_tokens": per, "finish": ["stop"] * n, "id": None, "model": self.model_id,
                "fingerprint": "stub-offline", "retries": 0, "http_error": None}


# ------------------------------------------------------------------ extraction / scoring
def extract(task: dict, arm: str, text: str) -> str:
    if task["family"] == "np_meeting":
        return text[text.find("SOLUTION:"):].strip() if "SOLUTION:" in text else text.strip()
    if arm == "S5" and "SOLUTION:" not in text:
        # benchmark format 'Day, HH:MM - HH:MM' (official regex); take the LAST such slot
        import re
        hits = re.findall(r"[A-Za-z]+, [0-9]+:[0-9]+ - [0-9]+:[0-9]+", text)
        return hits[-1] if hits else ""
    return extract_solution(text)


def score(task: dict, answer: str) -> dict:
    if task["family"] == "np_meeting":
        return score_meeting(answer, task)
    return score_answer(answer, task)


def vote_key(task: dict, answer: str) -> str:
    return canonical_meeting(answer) if task["family"] == "np_meeting" else canonical(parse_items(answer))


def plurality(task: dict, answers: list[str]):
    """Prespec rule: plurality over non-empty canonical answers; tie -> lowest index."""
    keys = [vote_key(task, a) for a in answers]
    counts = {}
    for k in keys:
        if k:
            counts[k] = counts.get(k, 0) + 1
    if not counts:
        return "", True
    top = max(counts.values())
    win = {k for k, v in counts.items() if v == top}
    for a, k in zip(answers, keys):
        if k in win:
            return a, len(win) > 1
    return "", True


# ------------------------------------------------------------------ one run
def run_arm(model, task: dict, arm: str, seed: int, cfg: dict, price: dict) -> dict:
    fam = task["family"]
    ceiling = cfg["ceilings"][fam][task["horizon"]]
    temp = cfg["arm_temperature"].get(arm, cfg["temperature"])
    mt = cfg["max_tokens"]
    calls, cum, st = [], {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, {"cost": 0.0, "exh": False}
    t0 = time.time()

    def call(messages, kind, *, n=1, guard=True):
        if guard:
            projected = cum["total_tokens"] + estimate_tokens("\n".join(m["content"] for m in messages)) + mt
            if projected > ceiling:
                st["exh"] = True
                return None
        out = model.complete(messages, seed, mt, n=n, temperature=temp, meta=task)
        c = tok_cost_usd(out["usage"], price)
        for k in cum:
            cum[k] += out["usage"].get(k, 0)
        st["cost"] += c
        calls.append({"call_index": len(calls) + 1, "kind": kind, "n": n, "messages": messages,
                      "outputs": out["texts"], "usage": out["usage"],
                      "sample_completion_tokens": out["sample_completion_tokens"], "finish": out["finish"],
                      "api_id": out["id"], "api_model": out["model"], "fingerprint": out["fingerprint"],
                      "retries": out["retries"], "http_error": out["http_error"], "cost_usd": round(c, 8),
                      "temperature": temp, "seed": seed})
        return out

    def user(text):
        return [{"role": "user", "content": text}]

    diag, vote_samples, sample_tok, prompt_tok = {}, None, None, None
    direct = prompts_r7.meet_direct_prompt(task) if fam == "np_meeting" else prompts.render_direct_prompt(task)
    extracted = ""
    if arm in ("A", "T0"):
        out = call(user(direct), "answer")
        extracted = extract(task, arm, out["texts"][0]) if out else ""
    elif arm == "S5":
        out = call(user(cfg["s5"][task["task_id"]]), "answer_5shot")
        extracted = extract(task, arm, out["texts"][0]) if out else ""
    elif arm == "V":
        nv = cfg["n_vote"][fam]
        out = call(user(direct), f"vote_n{nv}", n=nv, guard=False)
        vote_samples = [extract(task, arm, t) for t in out["texts"]]
        sample_tok, prompt_tok = out["sample_completion_tokens"], out["usage"]["prompt_tokens"]
        extracted, tie = plurality(task, vote_samples)
        diag["v7_tie"] = tie
    elif arm == "B":
        first = prompts_r7.meet_plan_prompt(task) if fam == "np_meeting" else prompts.render_plan_prompt(task)
        exe = prompts_r7.EXECUTION_INSTRUCTION_MEET if fam == "np_meeting" else prompts.EXECUTION_INSTRUCTION
        msgs = user(first)
        o1 = call(msgs, "plan")
        if o1:
            diag["plan_leak"] = "SOLUTION:" in o1["texts"][0]
            o2 = call(msgs + [{"role": "assistant", "content": o1["texts"][0]}, {"role": "user", "content": exe}], "execute")
            extracted = extract(task, arm, o2["texts"][0]) if o2 else ""
    elif arm == "Bb":
        pp = prompts_r7.meet_blind_plan_prompt(task) if fam == "np_meeting" else prompts_r7.cal_blind_plan_prompt(task)
        o1 = call(user(pp), "blind_plan")
        if o1:
            plan = o1["texts"][0]
            diag["plan_leak"] = "SOLUTION:" in plan
            ep = (prompts_r7.meet_blind_exec_prompt(task, plan) if fam == "np_meeting"
                  else prompts_r7.cal_blind_exec_prompt(task, plan))
            o2 = call(user(ep), "execute")
            extracted = extract(task, arm, o2["texts"][0]) if o2 else ""
    elif arm == "D":
        msgs = user(prompts.render_task(task) + "\n\n" + prompts.DECOMPOSE_INSTRUCTION)
        o1 = call(msgs, "decompose")
        if o1:
            o2 = call(msgs + [{"role": "assistant", "content": o1["texts"][0]},
                              {"role": "user", "content": prompts.EXECUTE_DECOMPOSED_INSTRUCTION}], "execute_decomposed")
            extracted = extract(task, arm, o2["texts"][0]) if o2 else ""
    elif arm == "C":
        msgs = user(direct)
        out = call(msgs, "answer")
        answer_text = out["texts"][0] if out else ""
        extracted = extract(task, arm, answer_text)
        rounds = 0
        while out is not None and rounds <= cfg["max_replans"] and not st["exh"]:
            chk = call(msgs + [{"role": "assistant", "content": answer_text},
                               {"role": "user", "content": prompts.CHECKER_INSTRUCTION}], "check")
            if chk is None or not checker_says_fail(chk["texts"][0]):
                break
            if rounds == cfg["max_replans"]:  # prespec: at most 2 re-plans (answer + 3 checks + 2 replans = 6 calls).
                break                         # NOTE run_grid.py's loop allowed a 3rd replan; not reused here.
            rounds += 1
            rep = call(msgs + [{"role": "assistant", "content": answer_text},
                               {"role": "assistant", "content": "CHECK: " + chk["texts"][0]},
                               {"role": "user", "content": prompts.REPLAN_INSTRUCTION}], "replan")
            if rep is None:
                break
            answer_text = rep["texts"][0]
            new = extract(task, arm, answer_text)
            if new:
                extracted = new
        diag["replans_used"] = rounds
    else:
        raise ValueError(arm)

    sc = score(task, extracted)
    return {
        "experiment_id": None, "mode": model.mode, "model": model.model_id, "task_id": task["task_id"],
        "family": fam, "horizon": task["horizon"], "arm": arm, "temperature": temp, "seed": seed,
        "prompt_version": prompts.PROMPT_VERSION, "prompt_version_r7": prompts_r7.PROMPT_VERSION_R7,
        "templates_sha256_r7": prompts_r7.templates_sha256(), "ceiling_tokens": ceiling,
        "extracted_answer": extracted, "pass": bool(sc["pass"]), "fail_reason": sc.get("fail_reason"),
        "vote_samples": vote_samples, "sample_completion_tokens": sample_tok, "vote_prompt_tokens": prompt_tok,
        "usage": {**cum, "by_call": [c["usage"] for c in calls]},
        "realized_tokens": cum["total_tokens"], "realized_cost_usd": round(st["cost"], 8),
        "budget_exhausted": st["exh"], "n_calls": len(calls), "calls": calls,
        "diag": {**diag, "wall_s": round(time.time() - t0, 2)}, "timestamp": utc_now(),
    }


# ------------------------------------------------------------------ setup (shared by live and batch modes)
def fingerprint(cfg, manifest_version, n_tasks, arms, backend, model_id) -> str:
    blob = json.dumps({"config_version": cfg["config_version"], "seeds": cfg["seeds"], "arms": arms,
                       "n_vote": cfg["n_vote"], "max_tokens": cfg["max_tokens"], "temperature": cfg["temperature"],
                       "ceilings": cfg["ceilings"], "manifest": manifest_version, "n_tasks": n_tasks,
                       "backend": backend, "model": model_id, "prompts_r7_sha": prompts_r7.templates_sha256()},
                      sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def subset_ids(path: str, expect_sha: str | None = None) -> set:
    ids = json.loads((BASE / path).read_text(encoding="utf-8"))
    if expect_sha:  # hash of the canonical LF serialisation (file on disk may carry CRLF)
        got = hashlib.sha256(json.dumps(ids, indent=0).encode()).hexdigest()
        if got != expect_sha:
            raise SystemExit(f"SUBSET HASH MISMATCH {path}: {got}")
    return set(ids)


def build_parser():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", choices=["np_calendar", "np_meeting"], default="np_calendar")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--arms", default=None,
                    help="comma list; default: M1 arms (no A; A := V1) for openai/stub, all arms for qwen")
    ap.add_argument("--backend", choices=["openai", "qwen", "vllm", "stub"], default="openai")
    ap.add_argument("--dry-run", action="store_true", help="stub model (live mode) / fake batch round trip (batch mode)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--experiment-id", default=None)
    ap.add_argument("--subset", default=None,
                    help="json list of task_ids; meeting defaults to r7/meeting_subset500.json; 'none' = all")
    ap.add_argument("--limit", type=int, default=None, help="first N tasks (dry-run / smoke only)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--max-cost-usd", type=float, default=R7_CONFIG["max_cost_usd"])
    ap.add_argument("--results-dir", default=str(HERE / "results"))
    ap.add_argument("--shuffle", action="store_true")
    ap.add_argument("--qwen-batch", type=int, default=8)
    ap.add_argument("--vllm-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--qwen-device", default="cuda")
    ap.add_argument("--max-tokens", type=int, default=None, help="SMOKE TESTS ONLY (changes the protocol hash)")
    ap.add_argument("--batch", choices=["build", "submit", "poll", "ingest"], default=None,
                    help="OpenAI Batch API mode (M1). build -> submit -> poll -> ingest (ingest builds the next round)")
    ap.add_argument("--estimate", action="store_true", help="print the M1 cost estimate at batch prices and exit")
    return ap


def setup(args) -> dict:
    backend = "stub" if (args.dry_run and not args.batch) else ("openai" if args.batch else args.backend)
    cfg = dict(R7_CONFIG)
    if args.max_tokens:
        cfg["max_tokens"] = args.max_tokens
    manifest = json.loads((BASE / (args.manifest or cfg["manifests"][args.family])).read_text(encoding="utf-8"))
    tasks = manifest["tasks"]
    sub = args.subset
    if sub is None and args.family in cfg["default_subset"]:
        sub, sha = cfg["default_subset"][args.family]
    else:
        sha = None
    if sub and sub != "none":
        keep = subset_ids(sub, sha)
        tasks = [t for t in tasks if t["task_id"] in keep]
    if args.limit:
        tasks = tasks[: args.limit]
    default_arms = cfg["arms"][args.family] if backend in ("qwen", "vllm") else cfg["arms_m1"][args.family]
    arms = [a.strip() for a in (args.arms or ",".join(default_arms)).split(",") if a.strip()]
    bad = [a for a in arms if a not in cfg["arms"][args.family]]
    if bad:
        raise SystemExit(f"arms not defined for {args.family}: {bad}")
    if "S5" in arms:
        cfg["s5"] = json.loads((HERE / "cal_5shot.json").read_text(encoding="utf-8"))
    model_id = args.model or cfg["model_default"]["openai" if args.batch else backend]
    price = cfg["batch_price_per_mtok_usd"] if args.batch else cfg["price_per_mtok_usd"][backend]
    mode_tag = ("batch" if args.batch else backend)
    exp = args.experiment_id or f"r7_{'dry' if args.dry_run else mode_tag}_{args.family}_" + \
        datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    rdir = Path(args.results_dir)
    rdir.mkdir(parents=True, exist_ok=True)
    jsonl = rdir / f"experiment_{exp}.jsonl"
    fp = fingerprint(cfg, manifest["manifest_version"], len(tasks), arms, mode_tag, model_id)
    side = jsonl.with_suffix(".protocol.json")
    if side.exists() and json.loads(side.read_text())["protocol_sha256"] != fp:
        raise SystemExit("PROTOCOL MISMATCH - start a new experiment id")
    if not side.exists():
        side.write_text(json.dumps({"protocol_sha256": fp, "config_version": cfg["config_version"],
                                    "prespec": cfg["prespec"], "manifest": manifest["manifest_version"],
                                    "n_tasks": len(tasks), "subset": sub, "arms": arms, "backend": mode_tag,
                                    "model": model_id, "prompts_r7_sha256": prompts_r7.templates_sha256(),
                                    "recorded": utc_now()}, indent=1))
    done, spent = set(), 0.0
    if jsonl.exists():
        for line in jsonl.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r["task_id"], r["arm"], r["seed"]))
                spent += r.get("realized_cost_usd", 0)
    plan = [(t, a, s) for t in tasks for a in arms for s in cfg["seeds"]]
    todo = [p for p in plan if (p[0]["task_id"], p[1], p[2]) not in done]
    if args.shuffle:
        random.Random(682).shuffle(todo)
    return {"cfg": cfg, "manifest": manifest, "tasks": tasks, "arms": arms, "backend": backend, "model_id": model_id,
            "price": price, "exp": exp, "jsonl": jsonl, "spent": spent, "plan": plan, "todo": todo, "rdir": rdir}


def finish_summary(jsonl: Path, spent: float):
    recs = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    by_arm = {}
    for r in recs:
        a = by_arm.setdefault(r["arm"], [0, 0, 0, 0])
        a[0] += 1
        a[1] += r["pass"]
        a[2] += bool(r["extracted_answer"].strip())
        a[3] += r["budget_exhausted"]
    print(f"DONE {len(recs)} runs ${spent:.4f}")
    for a, (n, p, parsed, ex_) in by_arm.items():
        print(f"  {a:3s} n={n:5d} pass/run={p / n:.3f} parsed={parsed / n:.3f} cap_hit={ex_ / n:.3f}")


# ------------------------------------------------------------------ cost estimate (M1, batch prices)
def estimate_m1() -> float:
    """Per-run token means from the old gpt-4o-mini logs (calendar) and from rendered prompt
    lengths (meeting, chars/4 calibrated on the calendar direct prompt). Completion tokens for
    meeting are an ASSUMPTION (500/sample, 450/plan)."""
    bp = R7_CONFIG["batch_price_per_mtok_usd"]
    cal = json.loads((BASE / R7_CONFIG["manifests"]["np_calendar"]).read_text(encoding="utf-8"))["tasks"]
    est_direct = sum(estimate_tokens(prompts.render_direct_prompt(t)) for t in cal) / len(cal)
    k = 446 / est_direct  # old logs: direct prompt = 446 tokens/run
    s5 = json.loads((HERE / "cal_5shot.json").read_text(encoding="utf-8"))
    s5_prompt = k * sum(estimate_tokens(p) for p in s5.values()) / len(s5)
    per_sample_v = 2251 / 5  # p8_full a_vote5 completion/run over 5 samples
    # arm: (prompt tokens/run, completion tokens/run)  — calendar, old logs (p5_grid, p5_grid_c2, p7_s1, p8_full)
    cal_rows = {"B": (1347, 434), "C": (2415, 1229), "D": (1492, 1037), "V(n=7)": (446, 7 * per_sample_v),
                "T0": (446, 516), "S5": (s5_prompt, 480), "Bb": (1347, 434)}
    meet_all = json.loads((HERE / "tasks_np_meeting_full.json").read_text(encoding="utf-8"))["tasks"]
    keep = subset_ids(*R7_CONFIG["default_subset"]["np_meeting"])
    mt = [t for t in meet_all if t["task_id"] in keep]
    mp = k * sum(estimate_tokens(prompts_r7.meet_direct_prompt(t)) for t in mt) / len(mt)
    mpl = k * sum(estimate_tokens(prompts_r7.meet_plan_prompt(t)) for t in mt) / len(mt)
    meet_rows = {"B": (2 * mpl + 450 + 60, 450 + 500), "V(n=5)": (mp, 5 * 500), "Bb": (2 * mpl + 450 + 60, 450 + 500)}
    total = 0.0
    print(f"M1 cost estimate at batch prices (in ${bp['input']}/Mtok, out ${bp['output']}/Mtok), 3 seeds")
    for fam, rows, n_tasks in (("calendar", cal_rows, len(cal)), ("meeting", meet_rows, len(mt))):
        for arm, (p, c) in rows.items():
            runs = n_tasks * 3
            usd = runs * (p * bp["input"] + c * bp["output"]) / 1e6
            total += usd
            print(f"  {fam:8s} {arm:7s} runs {runs:5d}  in {p:6.0f}  out {c:6.0f} tok/run  ${usd:6.2f}")
    print(f"  TOTAL ${total:.2f}  (meeting completions assumed; +/-30%)")
    return total


# ------------------------------------------------------------------ main (live / stub)
def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.estimate:
        estimate_m1()
        return EXIT_OK
    if args.batch:
        import batch_r7
        return batch_r7.dispatch(args)
    S = setup(args)
    cfg, todo, jsonl, exp = S["cfg"], S["todo"], S["jsonl"], S["exp"]
    if S["backend"] == "openai":
        model = R7OpenAI(S["model_id"])
    elif S["backend"] == "vllm":
        model = R7OpenAI(S["model_id"], base_url=args.vllm_url)
    elif S["backend"] == "qwen":
        from qwen_backend import QwenModel
        model = QwenModel(S["model_id"], device=args.qwen_device, max_batch=args.qwen_batch)
    else:
        model = R7Stub(S["model_id"])
    print(f"{exp} | {S['backend']}:{S['model_id']} | {args.family} | arms {S['arms']} | todo {len(todo)}/{len(S['plan'])} "
          f"| guard ${args.max_cost_usd} (spent ${S['spent']:.3f}) | workers {args.workers}", flush=True)
    lock = threading.Lock()
    state = {"spent": S["spent"], "written": 0, "stop": False, "t0": time.time()}

    def work(item):
        task, arm, seed = item
        if state["stop"]:
            return
        rec = run_arm(model, task, arm, seed, cfg, S["price"])
        rec["experiment_id"], rec["manifest_version"] = exp, S["manifest"]["manifest_version"]
        with lock:
            append_record(jsonl, rec)
            state["spent"] += rec["realized_cost_usd"]
            state["written"] += 1
            if state["spent"] > args.max_cost_usd:
                state["stop"] = True
            w = state["written"]
            if w % 50 == 0 or w == len(todo):
                rate = w / max(time.time() - state["t0"], 1e-6)
                print(f"[{w}/{len(todo)}] ${state['spent']:.3f} {rate:.2f} runs/s "
                      f"ETA {(len(todo) - w) / max(rate, 1e-9) / 3600:.1f} h", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for f in as_completed([ex.submit(work, it) for it in todo]):
            f.result()
    if state["stop"]:
        print(f"COST GUARD stop at ${state['spent']:.4f}")
        return EXIT_COST_STOP
    finish_summary(jsonl, state["spent"])
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
