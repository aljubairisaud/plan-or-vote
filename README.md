# plan-or-vote

Code, data and raw logs for the paper
**"Planning Structure or More Samples? Reliability of LLM Planning Strategies at Equal Token Spend"**.

Planning prompts (plan-then-act, check-and-replan, decompose) are compared with majority voting over direct
answers at the same mean token spend, on NATURAL PLAN calendar (1,000 tasks) and meeting (500 tasks) problems,
three runs per task and method, with gpt-4o-mini-2024-07-18 and Qwen2.5-7B-Instruct (4-bit).

- Pre-specification (registered before any outcome was inspected): https://osf.io/xc4hk
  (`code/r7/R7_PRESPEC.pdf`, SHA-256 in `code/r7/PRESPEC_HASH.txt`)
- Benchmark: [NATURAL PLAN](https://github.com/google-deepmind/natural-plan), commit `ca76db336072ff8931db43bc1ca8d381038cf073`, Apache-2.0.
  Task files in `code/` are derived from it.

## Layout

| Path | Contents |
|---|---|
| `code/r7/` | Confirmatory study: runner `run_r7.py`, prompts `prompts_r7.py` (+ frozen `../prompts.py`), batch helper, vLLM server script, task subsets, 5-shot examples |
| `code/r7/results/` | Raw logs of every model call (`experiment_*.jsonl.gz`), run protocols, analysis outputs (`analysis_*.json/.txt`, `near_miss_*.json`) |
| `code/` | Shared scorer (`scorer_v2.py`, matches the official evaluator), pilot runners and task manifests |
| `code/results/` | Raw logs of the pilot studies (135-task comparison `p5_grid*`, voting study `p7_s1`, `p8_full`) |
| `review/` | AI-assisted scoping review: search, screening (two runs A/B), quality scoring, snowballing, evidence matrix, PRISMA counts. Raw search-API responses are zipped. Full texts of papers are not included (copyright). |

## Experiments

| Experiment id | Model | Tasks | Runs |
|---|---|---|---|
| `r7_cal_m1` | gpt-4o-mini (OpenAI Batch API) | calendar 1,000 | 21,000 |
| `r7_meet_m1` | gpt-4o-mini (OpenAI Batch API) | meeting 500 | 4,500 |
| `r7_cal_m2v` + `r7_cal_m2v700` | Qwen2.5-7B, vLLM 0.8.5 | calendar 300 + 700 | 15,000 |
| `r7_cal_m2s300` | Qwen2.5-7B, transformers | calendar (partial) | 742, exploratory engine check only |

The two Qwen batches use identical settings (the runner refuses to extend an experiment with a different task
list) and are merged for analysis as `r7_cal_m2full`.

## Reproduce the analysis (no API calls)

Python 3.11, `pip install numpy matplotlib openai`.

```bash
cd code
gunzip -k r7/results/*.jsonl.gz results/*.jsonl.gz
cat r7/results/experiment_r7_cal_m2v.jsonl r7/results/experiment_r7_cal_m2v700.jsonl > r7/results/experiment_r7_cal_m2full.jsonl
python r7/analyze_r7.py --experiment r7_cal_m1     --family np_calendar
python r7/analyze_r7.py --experiment r7_meet_m1    --family np_meeting
python r7/analyze_r7.py --experiment r7_cal_m2full --family np_calendar
python r7/near_miss_r7.py r7_cal_m1               # exploratory near-miss / external checker
python r7/plot_r7.py fig_tokens_reliability.pdf r7_cal_m1 r7_meet_m1 r7_cal_m2full
```

Bootstrap: 10,000 task resamples, seed 682; TOST margin ±0.05; Holm correction.

## Re-run the models

- gpt-4o-mini: set `OPENAI_API_KEY`, then `python r7/run_r7.py --batch build|submit|poll|ingest ...` (see `r7/batch_r7.py`).
  Seeds are best-effort on the API, so re-runs are new samples, not exact replays.
- Qwen2.5-7B: start `r7/serve_vllm085.sh` (vLLM 0.8.5, bitsandbytes 4-bit, `unsloth/Qwen2.5-7B-Instruct-bnb-4bit`),
  then `python r7/run_r7.py --backend vllm --family np_calendar --experiment-id <id> --subset r7/qwen_subset300.json --arms A,B,C,D,V`.
  vLLM batches requests, so seeded samples are not bit-for-bit replayable.

## Licence

Code: MIT (see `LICENSE`). Task data derived from NATURAL PLAN remain under Apache-2.0.
