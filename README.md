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

## Reproduce all results (one command, no API key, no GPU)

```bash
pip install -r requirements.txt     # Python 3.11
python reproduce.py
```

This re-runs the pre-specified analysis on the raw logs of all 40,500 confirmatory runs (10,000 task-bootstrap
resamples, seed 682; TOST margin ±0.05; Holm correction), the exploratory near-miss analysis and the main figure
(`fig_tokens_reliability.pdf`), then checks every primary effect against the values reported in the paper.
It ends with `ALL PRIMARY RESULTS REPRODUCED` (about 10–20 minutes on a laptop).

Individual steps (run inside `code/`):

```bash
python r7/analyze_r7.py --experiment r7_cal_m1  --family np_calendar   # -> r7/results/analysis_r7_cal_m1.json
python r7/analyze_r7.py --experiment r7_meet_m1 --family np_meeting
python r7/near_miss_r7.py r7_cal_m1                                     # exploratory near-miss / external checker
python r7/plot_r7.py fig.pdf r7_cal_m1 r7_meet_m1 r7_cal_m2full
```

Sensitivity analyses (not pre-specified; added in internal review):

```bash
python r7/analyze_r7.py --experiment r7_cal_m1 --prompt-per-sample   # vote prompt paid once per sample -> analysis_<exp>_promptk.json
python r7/constraint_scoring_r7.py r7_cal_m1                          # 103 ambiguous-gold tasks scored by constraints -> results/constraint_scoring/ambiguous/
python r7/constraint_scoring_r7.py r7_cal_m1 --all                    # every task scored by constraints -> results/constraint_scoring/all/
```

## Layout

| Path | Contents |
|---|---|
| `reproduce.py` | One-command reproduction and check (above) |
| `code/r7/` | Confirmatory study: runner `run_r7.py`, prompts `prompts_r7.py` (+ frozen `../prompts.py`), analysis, batch helper, vLLM server script, task subsets, 5-shot examples |
| `code/r7/results/` | Raw log of every model call (`experiment_*.jsonl`, plain JSON lines), run protocols, analysis outputs (`analysis_*.json/.txt`, `near_miss_*.json`) |
| `code/` | Shared scorer (`scorer_v2.py`, matches the official evaluator; test: `test_np_parity.py`), pilot runners and task manifests |
| `code/results/` | Raw logs of the pilot studies (135-task comparison `p5_grid*`, voting study `p7_s1`, `p8_full`) |
| `review/` | AI-assisted scoping review: search, screening (two independent runs A/B), quality scoring, snowballing, evidence matrix, PRISMA counts, raw search-API responses, human screening check (`review/human_check/`: round 1 n=100, kappa 0.12; round 2 n=40 fresh blind records, kappa 0.20, in `round2/`) and the author full-text check of the 26 AI-excluded records it flagged (`review/fulltext_check_26/`: 4 studies added, 251 in total). Full texts of papers are not included (copyright). |

No file is compressed. The gpt-4o-mini calendar log is larger than GitHub's 100 MB file limit, so it is stored
as `experiment_r7_cal_m1.part1.jsonl` … `part3.jsonl` (whole lines); the analysis scripts read the parts automatically.

## Experiments

| Experiment id | Model | Tasks | Runs |
|---|---|---|---|
| `r7_cal_m1` | gpt-4o-mini (OpenAI Batch API) | calendar 1,000 | 21,000 |
| `r7_meet_m1` | gpt-4o-mini (OpenAI Batch API) | meeting 500 | 4,500 |
| `r7_cal_m2v` + `r7_cal_m2v700` | Qwen2.5-7B, vLLM 0.8.5 | calendar 300 + 700 | 15,000 |
| `r7_cal_m2s300` | Qwen2.5-7B, transformers | calendar (partial) | 742, exploratory engine check only |

The two Qwen batches use identical settings (the runner refuses to extend an experiment with a different task
list); `reproduce.py` merges them into `r7_cal_m2full` for analysis.

## Re-run the models (costs API credit / needs a GPU)

- gpt-4o-mini (about US$10 at batch prices): set `OPENAI_API_KEY`, then in `code/`
  `python r7/run_r7.py --batch build --family np_calendar --experiment-id <id>` followed by `--batch submit`,
  `--batch poll` and `--batch ingest`, repeated once per round (plan, check and replan steps need 2–6 rounds;
see the header of `r7/batch_r7.py`). `--dry-run` simulates the round trip offline.
  API seeds are best-effort, so re-runs are new samples, not exact replays.
- Qwen2.5-7B: start `r7/serve_vllm085.sh` (vLLM 0.8.5, bitsandbytes 4-bit, `unsloth/Qwen2.5-7B-Instruct-bnb-4bit`),
  then `python r7/run_r7.py --backend vllm --family np_calendar --experiment-id <id> --subset r7/qwen_subset300.json --arms A,B,C,D,V`.
  vLLM batches requests, so seeded samples are not bit-for-bit replayable.

## Licence

Code: MIT (see `LICENSE`). Task data derived from NATURAL PLAN remain under Apache-2.0.
