"""run_p7.py — P7 Stage-1 runner (RTAI reliability grid). Built on the frozen P5 stack.

Arms (EXPERIMENT-LOG run 10, predeclared 2026-11-09):
  a_vote5    one call, n=5 samples, canonical plurality vote (tie -> lowest index)
  a_vrerank5 n=5 candidates + one verifier call; answer = verifier's BEST pick
  a_bstrict  B flow with leak enforcement: plan containing SOLUTION -> ONE retry
             with PLAN_RETRY_INSTRUCTION, then execute (leak + retry logged)
  a_t03      direct @ temperature 0.3   (temperature IS the treatment)
  a_t00      direct @ temperature 0.0   (control)
  a_json     direct + json_schema strict response_format; JSON extraction with
             regex fallback (logged)

Diagnostics ("focus on everything"):
  * every API call retried w/ exponential backoff; logs id/model/system_fingerprint/
    finish_reason/usage/latency/retries/http_error
  * every run carries a `diag` block: leak flags, vote counts/tie/winner, verifier pick,
    json fallback, extraction source, ceiling margin, wall time
  * results/experiment_<id>.events.jsonl = structured event log
    (config/start/resume/warn/gates/end)
  * WARN lines for: empty answer, finish=length, ceiling>80%, vote tie, verifier
    unparsable, json fallback, leak retry

Usage:
  python run_p7.py --dry-run --experiment-id dryrun_p7
  $env:OPENAI_API_KEY=...; python run_p7.py --experiment-id p7_s1 --max-cost-usd 4
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import prompts
from run_mve import append_record, extract_solution, load_manifest, majority_vote, tok_cost_usd  # noqa: E402
from run_grid import GridStub, checker_says_fail  # noqa: E402  (reused machinery)
from scorer_v2 import canonical, parse_items  # noqa: E402

P7_CONFIG = {
    "config_version": "p7-s1-config-v1",
    "frozen_date": "2026-11-09",
    "model_default": "gpt-4o-mini-2024-07-18",
    "temperature": 0.7,
    "top_p": 1.0,
    "max_tokens": 1200,
    "verifier_max_tokens": 400,
    "n_vote": 5,
    "seeds": [201, 202, 203],
    "price_per_mtok_usd": {"input": 0.15, "output": 0.60},
    "ceilings": {"np_calendar": {"short": 6000, "medium": 8000, "long": 10000}},
    "arms": ["a_vote5", "a_vrerank5", "a_bstrict", "a_t03", "a_t00", "a_json"],
    "arm_temperature": {"a_t03": 0.3, "a_t00": 0.0},  # treatment disclosure
    "default_manifest": "tasks_np_calendar_scaled.json",
}
JSON_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "slot",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"day": {"type": "string"}, "start": {"type": "string"},
                           "end": {"type": "string"}},
            "required": ["day", "start", "end"],
            "additionalProperties": False,
        },
    },
}
EXIT_OK, EXIT_NO_KEY, EXIT_COST_STOP, EXIT_BAD = 0, 2, 3, 4


class Events:
    def __init__(self, path: Path):
        self.path = path

    def emit(self, kind: str, **kw):
        rec = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind, **kw}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


class LiveModel:
    """OpenAI wrapper: n-sample support, json_schema, retries w/ backoff, full logging."""

    mode = "live"

    def __init__(self, model_id: str, events: Events):
        import os
        from openai import OpenAI
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not key:
            raise SystemExit("OPENAI_API_KEY not set")
        self.client = OpenAI(api_key=key)
        self.model_id = model_id
        self.events = events

    def complete(self, messages, seed, max_tokens, *, n=1, temperature=None, response_format=None):
        last_err = None
        for attempt in range(5):
            try:
                kw = dict(model=self.model_id, messages=messages,
                          temperature=temperature, top_p=P7_CONFIG["top_p"],
                          max_tokens=max_tokens, seed=seed, n=n)
                if response_format:
                    kw["response_format"] = response_format
                resp = self.client.chat.completions.create(**kw)
                u = resp.usage
                usage = {"prompt_tokens": u.prompt_tokens, "completion_tokens": u.completion_tokens,
                         "total_tokens": u.total_tokens}
                texts = [c.message.content or "" for c in resp.choices]
                return {"texts": texts, "usage": usage,
                        "finish": [c.finish_reason for c in resp.choices],
                        "id": resp.id, "model": resp.model,
                        "fingerprint": getattr(resp, "system_fingerprint", None),
                        "retries": attempt, "http_error": None}
            except Exception as exc:  # noqa: BLE001
                last_err = f"{type(exc).__name__}: {exc}"[:200]
                self.events.emit("warn", where="api", attempt=attempt, error=last_err)
                time.sleep(2 ** attempt)
        return {"texts": [""] * n, "usage": {"prompt_tokens": 0, "completion_tokens": 0,
                                             "total_tokens": 0},
                "finish": ["error"] * n, "id": None, "model": self.model_id,
                "fingerprint": None, "retries": 5, "http_error": last_err}


class P7Stub(GridStub):
    mode = "dry_run"

    def complete(self, messages, seed, max_tokens, *, n=1, temperature=None, response_format=None):
        base = super().complete(messages, seed, max_tokens)
        h = int(hashlib.md5((messages[0]["content"] + str(seed)).encode()).hexdigest[:8], 16) if False else abs(hash(messages[0]["content"] + str(seed))) % 3
        slot = ["Monday 10:00 to 11:00", "Tuesday 14:00 to 15:00", "Monday 10:00 to 11:00"][h]
        if response_format:
            day, rng = slot.split(" ", 1)
            a, b = rng.split(" to ")
            return {"texts": ['{"day": "%s", "start": "%s", "end": "%s"}' % (day, a, b)],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
                    "finish": ["stop"], "id": "stub", "model": "stub", "fingerprint": "stub",
                    "retries": 0, "http_error": None}
        if "strict scheduler verifier" in messages[-1]["content"]:
            best = (h % 3) + 1
            return {"texts": [f"CHECKS: 1: ok; 2: ok; 3: ok\nBEST: {best}"],
                    "usage": {"prompt_tokens": 150, "completion_tokens": 30, "total_tokens": 180},
                    "finish": ["stop"], "id": "stub", "model": "stub", "fingerprint": "stub",
                    "retries": 0, "http_error": None}
        last = messages[-1]["content"]
        planish = "numbered plan" in last and "Do not give the final answer" in last
        if n == 1 and (planish or len(messages) >= 3):
            # single call that is a plan / retry / execute step: delegate to the P5 stub
            base = super().complete(messages, seed, max_tokens)
            return {"texts": [base["text"]], "usage": base["usage"],
                    "finish": [base["finish_reason"]], "id": "stub", "model": "stub",
                    "fingerprint": "stub", "retries": 0, "http_error": None}
        texts = []
        for k in range(n):
            pick = ["Monday 10:00 to 11:00", "Tuesday 14:00 to 15:00",
                    "Monday 10:00 to 11:00"][(h + k) % 3]
            texts.append(f"Reasoning...\nSOLUTION: {pick}")
        return {"texts": texts, "usage": {"prompt_tokens": 100, "completion_tokens": 40 * n,
                                          "total_tokens": 100 + 40 * n},
                "finish": ["stop"] * n, "id": "stub", "model": "stub", "fingerprint": "stub",
                "retries": 0, "http_error": None}


def extract_json_slot(text: str):
    m = re.search(r"\{[^{}]*\}", text, re.S)
    if m:
        try:
            j = json.loads(m.group(0))
            day, s, e = str(j.get("day", "")).strip(), str(j.get("start", "")).strip(), str(j.get("end", "")).strip()
            if day and s and e:
                return f"{day} {s} to {e}", True
        except json.JSONDecodeError:
            pass
    return extract_solution(text), False


def vote(answers: list[str]):
    pairs = [(a, canonical(parse_items(a))) for a in answers]
    valid = [(i, a, c) for i, (a, c) in enumerate(pairs) if c]
    if not valid:
        return "", True, {"n_valid": 0, "counts": {}, "tie": True}
    counts = {}
    for _, _, c in valid:
        counts[c] = counts.get(c, 0) + 1
    top = max(counts.values())
    winners = {c for c, v in counts.items() if v == top}
    tie = len(winners) > 1 or top * 2 <= len(valid)
    for i, a, c in valid:
        if c in winners:
            return a, tie, {"n_valid": len(valid),
                            "counts": {k[:40]: v for k, v in counts.items()},
                            "tie": tie, "winner_index": i}
    return valid[0][1], tie, {"n_valid": len(valid), "counts": {}, "tie": True}


def parse_best(text: str, n_cand: int):
    m = re.findall(r"(?i)BEST\s*[:\-]?\s*\**\s*(?:candidate\s*)?#?(\d+)", text)
    if m:
        i = int(m[-1])
        if 1 <= i <= n_cand:
            return i, m[-1]
    return None, (m[-1] if m else None)


def run_arm(model, task, arm, seed, cfg) -> dict:
    ceiling = cfg["ceilings"][task["family"]][task["horizon"]]
    temp = cfg["arm_temperature"].get(arm, cfg["temperature"])
    calls, diag = [], {"arm": arm, "temperature": temp}
    cum = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    cost = 0.0
    t0 = time.time()

    def call(messages, kind, max_tokens, *, n=1, response_format=None, call_seed=None):
        out = model.complete(messages, call_seed if call_seed is not None else seed,
                             max_tokens, n=n, temperature=temp, response_format=response_format)
        c = tok_cost_usd(out["usage"], cfg["price_per_mtok_usd"])
        for k in cum:
            cum[k] += out["usage"].get(k, 0)
        nonlocal cost
        cost += c
        calls.append({"call_index": len(calls) + 1, "kind": kind, "n": n,
                      "messages": messages if n == 1 else messages[:1],
                      "outputs": out["texts"], "usage": out["usage"],
                      "finish": out["finish"], "api_id": out["id"], "api_model": out["model"],
                      "fingerprint": out["fingerprint"], "retries": out["retries"],
                      "http_error": out["http_error"], "cost_usd": round(c, 8),
                      "temperature": temp, "seed": call_seed if call_seed is not None else seed})
        return out

    answers = []
    if arm == "a_vote5":
        out = call([{"role": "user", "content": prompts.render_direct_prompt(task)}],
                   "vote_n5", cfg["max_tokens"], n=cfg["n_vote"])
        answers = [extract_solution(t) for t in out["texts"]]
        extracted, tie, vdiag = vote(answers)
        diag.update(vote=vdiag, vote_samples=answers)
    elif arm == "a_vrerank5":
        out = call([{"role": "user", "content": prompts.render_direct_prompt(task)}],
                   "candidates_n5", cfg["max_tokens"], n=cfg["n_vote"])
        cands = [extract_solution(t) for t in out["texts"]]
        diag["candidates"] = cands
        listing = "\n".join(f"Candidate {i+1}: {c}" for i, c in enumerate(cands))
        vmsg = [{"role": "user",
                 "content": prompts.render_task(task) + "\n\n" + listing + "\n\n"
                            + prompts.VERIFIER_RERANK_INSTRUCTION}]
        vout = call(vmsg, "verifier", cfg["verifier_max_tokens"])
        pick, raw = parse_best(vout["texts"][0], len(cands))
        diag["verifier_pick"] = pick
        diag["verifier_raw_tail"] = vout["texts"][0][-160:]
        if pick is None:
            diag["verifier_unparsable"] = True
            extracted, _, vdiag = vote(cands)
            diag.update(vote=vdiag, fallback="vote")
        else:
            extracted = cands[pick - 1]
    elif arm == "a_bstrict":
        msgs = [{"role": "user", "content": prompts.render_plan_prompt(task)}]
        out1 = call(msgs, "plan", cfg["max_tokens"])
        plan = out1["texts"][0]
        leak = "SOLUTION:" in plan
        diag["plan_leak"] = leak
        if leak:
            diag["plan_retry"] = True
            rmsgs = msgs + [{"role": "assistant", "content": plan},
                            {"role": "user", "content": prompts.PLAN_RETRY_INSTRUCTION}]
            out1b = call(rmsgs, "plan_retry", cfg["max_tokens"])
            plan = out1b["texts"][0]
            diag["retry_leak_still"] = "SOLUTION:" in plan
        msgs = msgs + [{"role": "assistant", "content": plan},
                       {"role": "user", "content": prompts.EXECUTION_INSTRUCTION}]
        out2 = call(msgs, "execute", cfg["max_tokens"])
        answers = [extract_solution(out2["texts"][0])]
        extracted = answers[0]
    elif arm in ("a_t03", "a_t00", "a_json"):
        if arm == "a_json":
            msg = prompts.render_task(task) + "\n\n" + prompts.DIRECT_INSTRUCTION + "\n\n" + prompts.JSON_FORMAT_INSTRUCTION
            out = call([{"role": "user", "content": msg}], "answer_json", cfg["max_tokens"],
                       response_format=JSON_SCHEMA)
            extracted, ok = extract_json_slot(out["texts"][0])
            diag["json_parsed"] = ok
        else:
            out = call([{"role": "user", "content": prompts.render_direct_prompt(task)}],
                       "answer", cfg["max_tokens"])
            extracted = extract_solution(out["texts"][0])
        answers = [extracted]
    else:
        raise ValueError(arm)

    raw = "\n--\n".join(t for c in calls for t in c["outputs"])
    diag.update(extraction_source=calls[-1]["call_index"] if calls else None,
                ceiling_margin=round(1 - cum["total_tokens"] / ceiling, 3),
                wall_s=round(time.time() - t0, 2),
                n_calls=len(calls))
    warns = []
    if not extracted.strip():
        warns.append("empty_answer")
    if any(f == "length" for c in calls for f in c["finish"]):
        warns.append("finish_length")
    if cum["total_tokens"] > 0.8 * ceiling:
        warns.append("ceiling_80")
    if diag.get("vote", {}).get("tie"):
        warns.append("vote_tie")
    if diag.get("verifier_unparsable"):
        warns.append("verifier_unparsable")
    if diag.get("json_parsed") is False:
        warns.append("json_fallback")
    if diag.get("plan_retry"):
        warns.append("plan_leak_retry")
    diag["warns"] = warns
    return {
        "experiment_id": None, "mode": model.mode, "task_id": task["task_id"],
        "family": task["family"], "horizon": task["horizon"], "arm": arm,
        "temperature": temp, "seed": seed,
        "prompt_version": prompts.PROMPT_VERSION, "templates_sha256": prompts.templates_sha256(),
        "manifest_version": "np-cal-scaled-v1", "ceiling_tokens": ceiling,
        "raw_output": raw, "extracted_answer": extracted,
        "vote_samples": answers if arm in ("a_vote5",) else None,
        "usage": {**cum, "by_call": [c["usage"] for c in calls]},
        "realized_tokens": cum["total_tokens"], "realized_cost_usd": round(cost, 8),
        "budget_exhausted": cum["total_tokens"] > ceiling,
        "n_calls": len(calls), "calls": calls, "diag": diag,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def fingerprint(cfg, manifest):
    blob = json.dumps({"config_version": cfg["config_version"], "arms": cfg["arms"],
                       "seeds": cfg["seeds"], "arm_temperature": cfg["arm_temperature"],
                       "n_vote": cfg["n_vote"], "manifest": manifest["manifest_version"],
                       "prompts_sha": prompts.templates_sha256()}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=P7_CONFIG["default_manifest"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--experiment-id", default=None)
    ap.add_argument("--model", default=P7_CONFIG["model_default"])
    ap.add_argument("--arms", default=",".join(P7_CONFIG["arms"]))
    ap.add_argument("--runs", type=int, default=3, choices=[1, 2, 3])
    ap.add_argument("--max-cost-usd", type=float, default=4.0)
    ap.add_argument("--results-dir", default=str(BASE_DIR / "results"))
    ap.add_argument("--shuffle", action="store_true")
    args = ap.parse_args(argv)

    manifest = load_manifest(BASE_DIR / args.manifest)
    cfg = dict(P7_CONFIG)
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    bad = [a for a in arms if a not in cfg["arms"]]
    if bad:
        print("unknown arms:", bad)
        return EXIT_BAD
    seeds = cfg["seeds"][: args.runs]

    exp = args.experiment_id or ("dryrun_p7_" if args.dry_run else "p7_") + \
        datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    rdir = Path(args.results_dir)
    rdir.mkdir(parents=True, exist_ok=True)
    jsonl = rdir / f"experiment_{exp}.jsonl"
    events = Events(rdir / f"experiment_{exp}.events.jsonl")
    fp = fingerprint(cfg, manifest)

    done, spent = set(), 0.0
    if jsonl.exists():
        for line in jsonl.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r["task_id"], r["arm"], r["seed"]))
                spent += r.get("realized_cost_usd", 0)
    sidecar = jsonl.with_suffix(".protocol.json")
    if sidecar.exists() and json.loads(sidecar.read_text(encoding="utf-8"))["protocol_sha256"] != fp:
        print("PROTOCOL MISMATCH — start a new experiment id")
        return EXIT_BAD
    if not sidecar.exists():
        sidecar.write_text(json.dumps({"protocol_sha256": fp,
                                       "config_version": cfg["config_version"],
                                       "prompts_sha256": prompts.templates_sha256(),
                                       "recorded": datetime.now(timezone.utc).isoformat()}, indent=1))

    model = P7Stub(args.model) if args.dry_run else LiveModel(args.model, events)
    events.emit("start", experiment=exp, mode=model.mode, arms=arms, seeds=seeds,
                protocol=fp[:16], resume=len(done), spent=round(spent, 4))

    plan = [(t, a, s) for t in manifest["tasks"] for a in arms for s in seeds]
    todo = [p for p in plan if (p[0]["task_id"], p[1], p[2]) not in done]
    if args.shuffle:
        random.Random(682).shuffle(todo)
    print(f"experiment {exp} | {model.mode} | arms {arms} | todo {len(todo)}/{len(plan)} | "
          f"guard ${args.max_cost_usd} (spent ${spent:.3f})")

    written = 0
    warn_counts = {}
    t0 = time.time()
    for task, arm, seed in todo:
        if spent > args.max_cost_usd:
            events.emit("cost_stop", spent=round(spent, 4))
            print(f"COST GUARD stop at ${spent:.4f}")
            return EXIT_COST_STOP
        rec = run_arm(model, task, arm, seed, cfg)
        rec["experiment_id"] = exp
        rec["manifest_version"] = manifest["manifest_version"]  # run_arm's literal is scaled-only (p8_full records carry it; see log run 15)
        append_record(jsonl, rec)
        written += 1
        spent += rec["realized_cost_usd"]
        for w in rec["diag"]["warns"]:
            warn_counts[w] = warn_counts.get(w, 0) + 1
        if written % 50 == 0 or written == len(todo):
            events.emit("progress", written=written, total=len(todo),
                        spent=round(spent, 4), rate=round(written / max(time.time() - t0, 1), 2),
                        warns=warn_counts)
            print(f"[{written}/{len(todo)}] {arm} s{seed} ${rec['realized_cost_usd']:.5f} "
                  f"tot ${spent:.3f} warns {warn_counts}")

    # end-of-run gates (auto-diagnosis)
    recs = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    parse_ok = sum(1 for r in recs if r["extracted_answer"].strip()) / len(recs)
    exh = sum(1 for r in recs if r["budget_exhausted"]) / len(recs)
    gates = {"parseability": round(parse_ok, 4), "exhaustion": round(exh, 4),
             "warns": warn_counts}
    events.emit("end", runs=len(recs), cost=round(spent, 4), gates=gates)
    print(f"DONE {written} runs, ${spent:.4f}. GATES parseability={parse_ok:.4f} "
          f"exhaustion={exh:.4f} warns={warn_counts}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
