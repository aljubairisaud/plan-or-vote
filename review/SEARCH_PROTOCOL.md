# Systematic review protocol (merged P6 paper) — PRISMA 2020

Version 2, fixed 23 Nov 2026, before screening. Replaces the R1 arXiv-only protocol (kept in r1-review/ for the audit trail).

## Review question (RQ-R, unchanged since R1)
How do empirical studies evaluate and compare planning strategies (direct acting, plan-then-act,
replanning, hierarchical decomposition) for LLM agents on long-horizon tasks, and under what resource
conditions does upfront planning improve accuracy and run-to-run reliability?

## Sources and dates
| Source | Interface | Field rule |
|---|---|---|
| arXiv | export.arxiv.org API (`sr_search.py`) | A, C in abstract; B in title |
| Semantic Scholar (covers ACL Anthology, NeurIPS, ICLR, ICML, AAAI ...) | Graph API bulk search (`sr_search.py`) | A, B, C in title/abstract, then B in title (local filter) |
| Scopus | web, KFU access | TITLE-ABS-KEY(A) AND TITLE(B) AND TITLE-ABS-KEY(C) |
| IEEE Xplore | web, KFU access | Abstract(A) AND Document Title(B) AND Abstract(C) |
| Other methods | backward/forward citation searching of included studies + R1–R3 records | logged separately |

Window: 1 Jan 2021 – search date. Language: English.

## Search string (concept blocks, OR inside, AND between)
- A (LLM): "large language model", "language model agent", "LLM agent", "LLM-based agent", LLM, LLMs
- B (planning, in title): plan, plans, planning, planner, planners, replanning, decomposition
- C (agent / long task): agent, agents, "long-horizon", "multi-step"

Pilot (23 Nov): (1) B in abstract gave ~7,000 records, mostly papers that only use a planner → B moved to title.
(2) A 4th block D (benchmark/evaluation/comparison) dropped: it lost known relevant studies; comparison is judged at screening.
Sensitivity check: share of the R1–R3 known studies retrieved by the database search is reported.

## Eligibility
Include (all must hold):
- I1 LLM(s) used as the agent or planner.
- I2 Empirical study with measured task results (accuracy/success/reliability), or a benchmark that reports results for more than one planning strategy.
- I3 Compares at least two planning strategies (e.g. direct/ReAct vs plan-then-act, replanning, decomposition, learned when-to-plan), or reports how compute/sampling/reliability/horizon changes a planning result.
- I4 Tasks are multi-step / long-horizon in language, web, tool, travel, calendar, software, game or text-environment settings.
- I5 2021 or later, English, full text available (arXiv or peer-reviewed venue).

Exclude:
- E1 Surveys, position papers, editorials (kept as context only, never as evidence).
- E2 Robotics/embodied control or motion planning where planning is a control problem; classical (non-LLM) planners only.
- E3 Training method only (RL, fine-tuning) with no strategy comparison at inference.
- E4 No planning strategy comparison (single method vs non-planning baseline from another paper, or demo only).
- E5 Not about planning (word used in another sense, e.g. urban/financial planning, path planning datasets).

## Screening process
1. Title/abstract: two independent AI screeners (two independent runs of Claude Opus with separate prompts and no shared context (other model routes were unavailable on 23 Nov)) apply the criteria to every record
   (include / exclude + code / unsure). Any record marked include or unsure by either screener goes to full text.
   Agreement (Cohen's kappa) between the two screeners is reported.
2. Full text (amended 29 Nov 2026, before any full-text decision): two independent AI readers (separate Claude Opus runs,
   no shared context) read each retrieved full text (start of paper + experiment/evaluation sections) and decide
   include/exclude with a reason code. Disagreements and all includes are checked by the author; the author also checks
   a random 10% of agreed excludes, and the author–AI agreement on that sample is reported. Full texts that cannot be
   retrieved are reported as "reports not retrieved". AI use is disclosed.
   Amendment 30 Nov 2026 (after the two readers, before adjudication): disagreements (33) and the 10% audit sample of
   agreed excludes (6) are resolved by a THIRD independent AI adjudicator (Claude Opus) that sees both readers' notes
   and re-reads the paper. The paper must report this as AI adjudication, not as author verification, unless the author
   later re-checks the decisions personally. Language exclusions get code E7.
3a. Evidence organisation (30 Nov): all included studies are counted and listed (appendix); the main synthesis uses a
   core set = included studies with matched compute (C=1) or measured reliability (R=1) and a quality score above a
   threshold fixed before looking at results by strategy.
3. Quality appraisal (each included study, 0–2 per item): Q1 compute/tokens reported; Q2 baselines given an
   equal budget; Q3 repeated runs or variance reported; Q4 more than one task length/difficulty; Q5 statistical
   test or confidence interval; Q6 code or data released.
4. Data extraction (evidence matrix): strategies compared, model(s), benchmark, metrics, main result for planning,
   compute matched (C), reliability measured (R), horizon varied (H), quality score.

## Files
raw/*.jsonl (per source) → records.jsonl (deduplicated, rid) → screening/*.csv → included.csv → prisma_counts.json → PRISMA diagram.
