"""qwen_backend.py — local Qwen2.5-7B-Instruct (4-bit NF4) backend for run_r7.py.

Runs in WSL:  ~/thesis_pilot/.venv_us/bin/python r7/run_r7.py --backend qwen ...
Model: unsloth/Qwen2.5-7B-Instruct-bnb-4bit from the shared HF cache (D:\\Cache\\huggingface
= /mnt/d/Cache/huggingface), local_files_only (no downloads).

Batching: run_r7 worker threads submit requests; one GPU thread groups pending requests
(same temperature) into a batch of <= max_batch sequences, left-padded.
  * single request in the batch -> torch.manual_seed(seed) + num_return_sequences=n
    (per-call seed honoured exactly);
  * several requests -> sequences expanded, one batch seed = hash of the member seeds
    (logged as fingerprint 'batch-seed:<n>'); exact replay needs the same batch grouping.
Per-sample completion tokens = generated ids up to and including the first EOS.
"""
from __future__ import annotations

import os
import queue
import threading
import time
from concurrent.futures import Future

os.environ.setdefault("HF_HOME", "/mnt/d/Cache/huggingface" if os.name != "nt" else r"D:\Cache\huggingface")


class QwenModel:
    mode = "live_local"

    def __init__(self, model_id="unsloth/Qwen2.5-7B-Instruct-bnb-4bit", device="cuda", max_batch=8,
                 wait_s=0.05):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch, self.model_id, self.device = torch, model_id, device
        self.tok = AutoTokenizer.from_pretrained(model_id, local_files_only=True, padding_side="left")
        if self.tok.pad_token is None:
            self.tok.pad_token = self.tok.eos_token
        kw = {"local_files_only": True}
        if device == "cuda":
            kw.update(device_map={"": 0}, torch_dtype=torch.float16)
        else:  # CPU smoke tests with a small unquantised model only
            kw.update(torch_dtype=torch.float32)
        self.model = AutoModelForCausalLM.from_pretrained(model_id, **kw).eval()
        gc = self.model.generation_config
        eos = gc.eos_token_id
        self.eos = set(eos if isinstance(eos, list) else [eos])
        self.max_batch, self.wait_s = max_batch, wait_s
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=self._loop, daemon=True).start()

    # ---- public API (same shape as R7OpenAI.complete)
    def complete(self, messages, seed, max_tokens, *, n=1, temperature=0.7, meta=None):
        fut: Future = Future()
        self.q.put({"messages": messages, "seed": seed, "max_tokens": max_tokens, "n": n,
                    "temperature": temperature, "fut": fut})
        return fut.result()

    # ---- GPU thread
    def _loop(self):
        while True:
            first = self.q.get()
            batch, size = [first], first["n"]
            deadline = time.time() + self.wait_s
            while size < self.max_batch:
                try:
                    r = self.q.get(timeout=max(0.0, deadline - time.time()))
                except queue.Empty:
                    break
                if r["temperature"] != first["temperature"] or size + r["n"] > self.max_batch:
                    self.q.put(r)  # different temperature / too big: next batch
                    break
                batch.append(r)
                size += r["n"]
            try:
                self._run(batch)
            except Exception as exc:  # noqa: BLE001
                for r in batch:
                    if not r["fut"].done():
                        r["fut"].set_result(self._error(r, exc))

    def _error(self, r, exc):
        n = r["n"]
        return {"texts": [""] * n, "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "sample_completion_tokens": [0] * n, "finish": ["error"] * n, "id": None, "model": self.model_id,
                "fingerprint": None, "retries": 0, "http_error": f"{type(exc).__name__}: {exc}"[:200]}

    def _run(self, batch):
        torch = self.torch
        prompts = [self.tok.apply_chat_template(r["messages"], tokenize=False, add_generation_prompt=True)
                   for r in batch]
        temp = batch[0]["temperature"]
        max_new = max(r["max_tokens"] for r in batch)
        gen_kw = dict(max_new_tokens=max_new, pad_token_id=self.tok.pad_token_id, repetition_penalty=1.0)
        gen_kw.update(dict(do_sample=True, temperature=temp, top_p=1.0, top_k=0) if temp > 0 else dict(do_sample=False))
        if len(batch) == 1:
            r = batch[0]
            enc = self.tok(prompts, return_tensors="pt").to(self.model.device)
            torch.manual_seed(r["seed"])
            seed_tag = f"seed:{r['seed']}"
            with torch.no_grad():
                out = self.model.generate(**enc, num_return_sequences=r["n"], **gen_kw)
            owners = [0] * r["n"]
        else:
            expanded, owners = [], []
            for i, (r, p) in enumerate(zip(batch, prompts)):
                expanded += [p] * r["n"]
                owners += [i] * r["n"]
            enc = self.tok(expanded, return_tensors="pt", padding=True).to(self.model.device)
            bseed = (sum(r["seed"] * (j + 1) for j, r in enumerate(batch)) * 7919) % (2 ** 31)
            torch.manual_seed(bseed)
            seed_tag = f"batch-seed:{bseed}"
            with torch.no_grad():
                out = self.model.generate(**enc, **gen_kw)
        plen = enc["input_ids"].shape[1]
        gen = out[:, plen:].tolist()
        per_owner = {}
        for owner, ids in zip(owners, gen):
            k = len(ids)
            for j, t in enumerate(ids):
                if t in self.eos:
                    k = j + 1
                    break
            text = self.tok.decode(ids[:k], skip_special_tokens=True)
            finish = "stop" if k < len(ids) or (ids and ids[k - 1] in self.eos) else "length"
            per_owner.setdefault(owner, []).append((text, k, finish))
        for i, r in enumerate(batch):
            items = per_owner[i]
            p_tok = len(self.tok(prompts[i])["input_ids"])
            ctoks = [k for _, k, _ in items]
            r["fut"].set_result({
                "texts": [t for t, _, _ in items],
                "usage": {"prompt_tokens": p_tok, "completion_tokens": sum(ctoks), "total_tokens": p_tok + sum(ctoks)},
                "sample_completion_tokens": ctoks, "finish": [f for _, _, f in items], "id": None,
                "model": self.model_id, "fingerprint": seed_tag, "retries": 0, "http_error": None})
