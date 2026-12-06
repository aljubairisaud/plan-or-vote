"""batch_r7.py — OpenAI Batch API mode for run_r7.py (M1, gpt-4o-mini, 50% batch price).

Round-based replay. Each (task, arm, seed) run is replayed through run_r7.run_arm with a model
that answers from a local response cache and raises NeedRequest at the first call it has no
response for. So round k holds every run's next call, built from round k-1 outputs:
A/T0/S5/V finish in 1 round, B/D/Bb in 2, C in up to 6. Runs that finish are written to
results/experiment_<id>.jsonl in the live record format (resume / sidecar / cost guard shared).
custom_id = task_id|arm|seed|step.

  python r7/run_r7.py --batch build  --family np_calendar --experiment-id r7_m1_cal   # writes request files only
  python r7/run_r7.py --batch submit --experiment-id r7_m1_cal ...                     # uploads (author runs it)
  python r7/run_r7.py --batch poll   --experiment-id r7_m1_cal ...                     # status only, no loop
  python r7/run_r7.py --batch ingest --experiment-id r7_m1_cal ...                     # download, cache, build next round
Add --dry-run to submit/poll/ingest to fake the round trip with the R7 stub (no network).
State: r7/batch/<experiment_id>/state.json, responses.jsonl (cache), round_<k>_part<j>.jsonl (+ _output).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import run_r7 as R
from run_mve import append_record, estimate_tokens

MAX_LINES, MAX_BYTES = 50_000, 180 * 1024 * 1024  # OpenAI batch file limits (50k requests / 200 MB)
EST_COMPLETION_PER_SAMPLE = 500  # cost-guard projection for not-yet-answered requests
MAX_ATTEMPTS = 5


class NeedRequest(Exception):
    def __init__(self, cid, body):
        super().__init__(cid)
        self.cid, self.body = cid, body


class ReplayModel:
    mode = "batch"

    def __init__(self, model_id, cache):
        self.model_id, self.cache, self.ctx, self.step = model_id, cache, None, 0

    def start(self, task_id, arm, seed):
        self.ctx, self.step = (task_id, arm, seed), 0

    def complete(self, messages, seed, max_tokens, *, n=1, temperature=0.7, meta=None):
        self.step += 1
        cid = "|".join(map(str, (*self.ctx, self.step)))
        if cid in self.cache:
            return self.cache[cid]
        body = {"model": self.model_id, "messages": messages, "temperature": temperature,
                "top_p": R.R7_CONFIG["top_p"], "max_tokens": max_tokens, "seed": seed, "n": n}
        if n > 1:
            body["logprobs"] = True
        raise NeedRequest(cid, body)


# ------------------------------------------------------------------ state
def bdir(exp):
    d = R.HERE / "batch" / exp
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_state(exp):
    p = bdir(exp) / "state.json"
    return json.loads(p.read_text()) if p.exists() else {"experiment": exp, "rounds": [], "attempts": {}}


def save_state(exp, st):
    (bdir(exp) / "state.json").write_text(json.dumps(st, indent=1))


def load_cache(exp):
    p, c = bdir(exp) / "responses.jsonl", {}
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                x = json.loads(line)
                c[x["custom_id"]] = x["resp"]
    return c


def open_round(st):
    return next((r for r in st["rounds"] if r["status"] != "ingested"), None)


# ------------------------------------------------------------------ build
def build(args) -> int:
    S = R.setup(args)
    exp = S["exp"]
    st = load_state(exp)
    o = open_round(st)
    if o:
        print(f"round {o['k']} is '{o['status']}' - poll/ingest it before building the next round")
        return R.EXIT_BAD
    cache = load_cache(exp)
    model = ReplayModel(S["model_id"], cache)
    reqs, finished, spent = [], 0, S["spent"]
    for task, arm, seed in S["todo"]:
        model.start(task["task_id"], arm, seed)
        try:
            rec = R.run_arm(model, task, arm, seed, S["cfg"], S["price"])
        except NeedRequest as nr:
            reqs.append({"custom_id": nr.cid, "method": "POST", "url": "/v1/chat/completions", "body": nr.body})
            continue
        rec.update(experiment_id=exp, manifest_version=S["manifest"]["manifest_version"], mode="batch",
                   batch_round=max([r["k"] for r in st["rounds"]], default=0))
        append_record(S["jsonl"], rec)
        spent += rec["realized_cost_usd"]
        finished += 1
    bp = S["price"]
    est = sum((estimate_tokens("\n".join(m["content"] for m in q["body"]["messages"])) * bp["input"]
               + q["body"]["n"] * EST_COMPLETION_PER_SAMPLE * bp["output"]) / 1e6 for q in reqs)
    print(f"{exp}: wrote {finished} finished runs (spent ${spent:.3f}); next round needs {len(reqs)} requests "
          f"(est ${est:.3f} at batch price)")
    if not reqs:
        print("ALL RUNS COMPLETE")
        R.finish_summary(S["jsonl"], spent)
        return R.EXIT_OK
    if spent + est > args.max_cost_usd:
        print(f"COST GUARD: ${spent:.2f} + ${est:.2f} > ${args.max_cost_usd} - round not written")
        return R.EXIT_COST_STOP
    k = len(st["rounds"]) + 1
    files, part, lines, size = [], None, 0, 0
    for q in reqs:
        line = json.dumps(q, ensure_ascii=False) + "\n"
        if part is None or lines >= MAX_LINES or size + len(line.encode()) > MAX_BYTES:
            part = bdir(exp) / f"round_{k}_part{len(files) + 1}.jsonl"
            part.write_text("", encoding="utf-8")
            files.append(part.name)
            lines, size = 0, 0
        with part.open("a", encoding="utf-8") as fh:
            fh.write(line)
        lines += 1
        size += len(line.encode())
    st["rounds"].append({"k": k, "status": "built", "files": files, "n_requests": len(reqs),
                         "est_usd": round(est, 4), "batch_ids": [], "built": R.utc_now(),
                         "family": args.family, "arms": S["arms"]})
    save_state(exp, st)
    print(f"round {k}: {len(reqs)} requests in {files} (NOT uploaded)")
    return R.EXIT_OK


# ------------------------------------------------------------------ submit / poll / fetch
def client():
    from openai import OpenAI
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise SystemExit("OPENAI_API_KEY not set (set it in this PowerShell session only)")
    return OpenAI(api_key=key)


def submit(args) -> int:
    exp = args.experiment_id
    st = load_state(exp)
    o = open_round(st)
    if not o or o["status"] != "built":
        print("no built round to submit")
        return R.EXIT_BAD
    d = bdir(exp)
    if args.dry_run:
        o["batch_ids"] = [f"stub_{exp}_r{o['k']}_{f}" for f in o["files"]]
    else:
        c = client()
        for f in o["files"]:
            up = c.files.create(file=open(d / f, "rb"), purpose="batch")
            b = c.batches.create(input_file_id=up.id, endpoint="/v1/chat/completions", completion_window="24h",
                                 metadata={"experiment": exp, "round": str(o["k"]), "file": f})
            o["batch_ids"].append(b.id)
    o["status"], o["submitted"] = "submitted", R.utc_now()
    save_state(exp, st)
    print(f"round {o['k']} submitted: {o['batch_ids']}")
    return R.EXIT_OK


def poll(args) -> int:
    exp = args.experiment_id
    st = load_state(exp)
    o = open_round(st)
    if not o or o["status"] == "built":
        print(f"nothing in flight ({'round %d built, not submitted' % o['k'] if o else 'no open round'})")
        return R.EXIT_OK
    if args.dry_run:
        o["status"], o["batch_status"] = "completed", {b: "completed" for b in o["batch_ids"]}
    else:
        c = client()
        stat, outs = {}, {}
        for bid in o["batch_ids"]:
            b = c.batches.retrieve(bid)
            stat[bid] = b.status
            outs[bid] = {"output_file_id": b.output_file_id, "error_file_id": b.error_file_id,
                         "counts": b.request_counts.model_dump() if b.request_counts else None}
        o["batch_status"], o["batch_files"] = stat, outs
        if all(s in ("completed", "failed", "expired", "cancelled") for s in stat.values()):
            o["status"] = "completed"
    save_state(exp, st)
    print(f"round {o['k']}: {o.get('batch_status')} -> {o['status']}")
    return R.EXIT_OK


def fake_outputs(args, o):
    """Stub round trip: answer every request with R7Stub in the Batch API output-line format."""
    S = R.setup(args)
    tasks = {t["task_id"]: t for t in S["manifest"]["tasks"]}
    stub = R.R7Stub("stub-batch")
    lines = []
    for f in o["files"]:
        for raw in (bdir(args.experiment_id) / f).read_text(encoding="utf-8").splitlines():
            q = json.loads(raw)
            b = q["body"]
            out = stub.complete(b["messages"], b["seed"], b["max_tokens"], n=b["n"], temperature=b["temperature"],
                                meta=tasks[q["custom_id"].split("|")[0]])
            choices = [{"index": i, "message": {"role": "assistant", "content": t}, "finish_reason": "stop",
                        "logprobs": ({"content": [{}] * tok} if b.get("logprobs") else None)}
                       for i, (t, tok) in enumerate(zip(out["texts"], out["sample_completion_tokens"]))]
            lines.append({"id": "batch_req_stub", "custom_id": q["custom_id"], "error": None,
                          "response": {"status_code": 200, "request_id": "stub",
                                       "body": {"id": "chatcmpl-stub", "model": b["model"], "choices": choices,
                                                "usage": out["usage"], "system_fingerprint": "stub-batch"}}})
    return lines


def ingest(args) -> int:
    exp = args.experiment_id
    st = load_state(exp)
    o = open_round(st)
    if not o or o["status"] != "completed":
        print("no completed round to ingest (run poll first)")
        return R.EXIT_BAD
    d = bdir(exp)
    if args.dry_run:
        lines = fake_outputs(args, o)
    else:
        c, lines = client(), []
        for bid, fids in o["batch_files"].items():
            for key in ("output_file_id", "error_file_id"):
                if fids.get(key):
                    txt = c.files.content(fids[key]).text
                    (d / f"round_{o['k']}_{bid}_{key}.jsonl").write_text(txt, encoding="utf-8")
                    lines += [json.loads(x) for x in txt.splitlines() if x.strip()]
    (d / f"round_{o['k']}_output.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    n_of = {}
    for f in o["files"]:
        for raw in (d / f).read_text(encoding="utf-8").splitlines():
            q = json.loads(raw)
            n_of[q["custom_id"]] = q["body"]["n"]
    missing = set(n_of) - {x["custom_id"] for x in lines}  # expired/cancelled requests: retried next round
    n_ok, n_err = 0, len(missing)
    with (d / "responses.jsonl").open("a", encoding="utf-8") as fh:
        for cid in missing:
            st["attempts"][cid] = st["attempts"].get(cid, 0) + 1
            if st["attempts"][cid] >= MAX_ATTEMPTS:
                fh.write(json.dumps({"custom_id": cid, "resp": R.error_response(n_of[cid], "gpt-4o-mini",
                                                                                "no result after retries")}) + "\n")
        for x in lines:
            cid = x["custom_id"]
            resp = x.get("response") or {}
            if resp.get("status_code") == 200 and not x.get("error"):
                body = resp["body"]
                rr = R.normalize_body(body, len(body.get("choices") or []))
                n_ok += 1
            else:
                st["attempts"][cid] = st["attempts"].get(cid, 0) + 1
                n_err += 1
                if st["attempts"][cid] < MAX_ATTEMPTS:
                    continue  # not cached -> re-requested in the next round
                rr = R.error_response(n_of.get(cid, 1), "gpt-4o-mini", json.dumps(x.get("error") or resp)[:200])
            fh.write(json.dumps({"custom_id": cid, "resp": rr}) + "\n")
    o["status"], o["ingested"], o["n_ok"], o["n_err"] = "ingested", R.utc_now(), n_ok, n_err
    save_state(exp, st)
    print(f"round {o['k']} ingested: {n_ok} ok, {n_err} errors (errors are retried next round, max {MAX_ATTEMPTS})")
    return build(args)


def dispatch(args) -> int:
    if not args.experiment_id:
        raise SystemExit("--experiment-id is required in batch mode")
    return {"build": build, "submit": submit, "poll": poll, "ingest": ingest}[args.batch](args)
