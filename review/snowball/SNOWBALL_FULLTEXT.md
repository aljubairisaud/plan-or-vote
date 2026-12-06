# Citation snowballing, round 1: full-text assessment

Date: 4 Dec 2026. Input: the 44 include + unsure records from title/abstract screening (`screen_snowball.csv`, see `SNOWBALL_REPORT.md`).

## Method
- **Retrieval**: `sr_snowball_ft_fetch.py` (new; imports `get`, `pdf_text` and `view` from `../sr_fulltext_fetch.py` without changing it). Order: arXiv PDF (`export.arxiv.org` mirror, because `arxiv.org` was very slow from this machine; the first 6 PDFs came from `arxiv.org`), then the Semantic Scholar `openAccessPdf`. pypdf text, with a reader view as in the main review. There was a 3 s delay between records. Outputs: `fulltext/txt/<sid>.txt`, `fulltext/view/<sid>.txt`, `fulltext/fetch_log.csv`, `fulltext/fetch.out`.
- **Eligibility**: `../fulltext/FT_CRITERIA.txt` applied unchanged (I1-I5, E1-E6, flags C/R/H) to each full text. The reader view and keyword searches of the full text were used (baselines, tables, token/cost, runs/seeds/std, horizon/difficulty). Output: `ft_decisions.csv` (sid,decision,code,C,R,H,note).
- **Quality and extraction**: `../quality/QE_CRITERIA.txt` (Q1-Q6, 0-2) plus the extraction fields. Output: `quality.csv`, with the same header as `../quality/out/q*.csv` but `sid` in place of `rid`.
- **Core rule**: the same as `../sr_matrix.py`. C = C flag or Q2 = 2. R = R flag or Q3 = 2. H = H flag or Q4 = 2. core = (C or R) and Qtotal >= 6. Output: `evidence_matrix_snowball.csv`, which has the same columns as `../evidence_matrix.csv` with `sid` in place of `rid`. `via` = `single_AI_reader`.
- **Reader**: a **single AI reader (Claude Opus)** did eligibility, quality scoring and extraction. Unlike the main review (two AI readers + adjudication), there was no second reader, so no agreement statistic is available. Borderline calls are listed below so they can be checked.
- **Duplicates**: the 44 titles and arXiv ids were compared with the 209 studies in `../evidence_matrix.csv` using fuzzy title matching (all best matches were below 0.65 similarity) and arXiv id matching. No duplicates were found. The three closest titles were checked by hand and are different papers: S0004 CoEx vs R0157 WorldEvolver, S0182 InfoSeeker vs R0048, and S0186 vs R1306. The known WALL-E 2.0 pair (S0050/S0189) had already been excluded at title/abstract (E4), so it did not reach this stage.
- No existing file was modified except for the new `snowball_fulltext` key in `../prisma_counts.json`.

## Counts
| Step | n |
|---|---|
| Reports sought (include 10 + unsure 34) | 44 |
| Reports not retrieved | 1 (S0176, MDPI *Appl. Sci.*; publisher PDF returned HTTP 403, no other open copy) |
| Reports retrieved and assessed in full text | 43 |
| Excluded at full text | 6 in total: 5 assessed + S0176 recorded as E6 |
| - E4 no planning-strategy comparison in own results | 4 (S0012 WorldCoder, S0023 Agentless, S0067 PSE, S0081 Agent S) |
| - E5 not planning in this sense | 1 (S0019 trading task decomposition) |
| - E6 full text not usable / not retrieved | 1 (S0176) |
| Duplicates of studies already included | 0 |
| **Included (new studies)** | **38** |
| Flags among included: C / R / H (rule-combined) | 4 / 12 / 16 |
| **Core (C or R, Qtotal >= 6)** | **8**: S0039, S0045, S0061, S0088, S0090, S0169, S0233, S0245 |
| planning_helps (all 38) | yes 30, mixed 6, depends 2 |
| planning_helps (8 core) | yes 6, mixed 1, depends 1 |
| Mean Q1-Q6 | 1.18 / 0.61 / 0.71 / 1.42 / 0.53 / 0.95 |

PRISMA note: S0176 is a "report not retrieved". It is also coded E6 in `ft_decisions.csv` so that every sid has exactly one line. In `prisma_counts.json`, `assessed_fulltext` = 43 and `excluded` = 6 (5 assessed + 1 not retrieved).

## Included studies
| sid | Title | Year | arXiv / DOI | C | R | H | Qtotal | Core | Planning helps | Finding (one line) |
|---|---|---|---|---|---|---|---|---|---|---|
| S0004 | CoEx - Co-evolving World-model and Exploration | 2025 | arXiv:2507.22281 | 0 | 0 | 1 | 4 | no | yes | Subgoal-level hierarchical planning with an updated belief state beat ReAct and HiAgent on PDDL (73.3 vs 60.0/66.7 SR) and ReAct/Reflexion on Jericho |
| S0006 | ReflAct: World-Grounded Decision Making in LLM Agents via Goal-State Reflection | 2025 | arXiv:2505.15182 | 0 | 0 | 0 | 3 | no | mixed | Plan-and-Act was close to ReAct (GPT-4o 55.0 vs 56.0 avg) and below it for Llama-8B |
| S0015 | SwiftSage: A Generative Agent with Fast and Slow Thinking for Complex Interactive Tasks | 2023 | arXiv:2305.17390 | 0 | 0 | 1 | 5 | no | yes | SwiftSage subgoal planning scored 84.7 vs ReAct 36.4, Reflexion 45.3, SayCan 33.8, using about 757 vs 1,856-2,983 tokens per action |
| S0032 | GameBench: Evaluating Strategic Reasoning Abilities of LLM Agents | 2024 | arXiv:2406.06613 | 0 | 0 | 0 | 6 | no | mixed | CoT and RAP scaffolds raised GPT-4 above random, but no agent reached human level |
| S0034 | Self-Simulation as Knowledge Restatement in LLM Agents | 2026 | arXiv:2611.38541 | 0 | 0 | 0 | 4 | no | yes | True next observations raised decision accuracy 8-11 points while self-simulation changed it by at most 1.2, yet self-simulated lookahead raised Qwen-27B episode success 81.3% ... |
| S0035 | Self-Improving Agents with World Model Predictive Paths | 2026 | arXiv:2610.28945 | 0 | 0 | 0 | 5 | no | yes | Multi-candidate world-model lookahead raised ALFWorld SR@1 to 65.7 vs ReAct 20.1 (Gemma) but trailed ReAct on ScienceWorld with Qwen3.5-9B |
| S0039 | AutoManual: Constructing Instruction Manuals by LLM Agents via Interactive Environmental Learning | 2024 | arXiv:2405.16247 | 0 | 1 | 0 | 7 | **yes** | yes | Rule-manual-guided planning reached 97.4% (GPT-4-turbo) on ALFWorld vs ReAct, Reflexion and AdaPlanner, with one human example |
| S0045 | R-WoM: Retrieval-augmented World Model For Computer-use Agents | 2025 | arXiv:2510.11892 | 0 | 1 | 1 | 6 | **yes** | yes | Grounded lookahead beat vanilla, RAG and WebDreamer by 5.6-23.4% relative over three runs |
| S0052 | WebPilot: A Versatile and Autonomous Multi-Agent System for Web Task Execution with Strategic Exploration | 2024 | arXiv:2408.15978 | 0 | 0 | 0 | 3 | no | yes | Hierarchical decomposition plus MCTS reached 37.2% SR on WebArena, 93% relative over tree search |
| S0061 | How Much Skill Orchestration Can LLM Agents Compile Away? Execution-Grounded Specialization for Token-Efficient Skill Use | 2026 | arXiv:2611.10022 | 0 | 1 | 0 | 8 | **yes** | mixed | Zero-shot compiled plans were brittle and used 1.24x tokens |
| S0071 | Tree Search for Language Model Agents | 2024 | arXiv:2407.01476 | 1 | 0 | 1 | 5 | no | yes | Tree search raised GPT-4o success 18.9% to 26.4% (VWA) and 15.0% to 19.2% (WA) |
| S0072 | m&m's: A Benchmark to Evaluate Tool-Use for multi-step multi-modal Tasks | 2024 | arXiv:2403.11085 | 0 | 0 | 1 | 7 | no | yes | All models selected tools better with multi-step upfront planning than step-by-step (smaller gap for larger models), using fewer tokens |
| S0073 | ToolChain*: Efficient Action Space Navigation in Large Language Models with A* Search | 2023 | arXiv:2310.13227 | 0 | 0 | 0 | 5 | no | yes | A* tree search beat open-loop GPT, ReAct, AdaPlanner and other tree searches by 3.1% on tool-use planning, needing 7.35x less time |
| S0082 | Mobile-Agent-v2: Mobile Device Operation Assistant with Effective Navigation via Multi-Agent Collaboration | 2024 | arXiv:2406.01014 | 0 | 0 | 1 | 4 | no | yes | Adding a planning agent and multi-agent split raised task completion over 30% vs the single-agent baseline |
| S0084 | HyperMCTS: Hypergraph-Augmented MCTS for Long-Horizon LLM Agents | 2026 | arXiv:2609.33920 | 1 | 0 | 0 | 5 | no | yes | All search and reflection methods beat ReAct |
| S0088 | Solving a Million-Step LLM Task with Zero Errors | 2025 | arXiv:2511.09030 | 0 | 1 | 1 | 7 | **yes** | yes | Extreme decomposition with per-step voting solved a 1,048,575-step task with zero errors |
| S0090 | DynaDrive-Bench: Evaluating LLM Driving Agents on User Experience in a Dynamic City | 2026 | arXiv:2611.39889 | 0 | 1 | 1 | 10 | **yes** | yes | Simulate-before-acting raised mean scores from 34.6 to 48.2 across all eight agents, mainly on hard days, at 1.7-3.3x input tokens |
| S0102 | MCP-Cosmos: World Model-Augmented Agents for Complex Task Execution in MCP Environments | 2026 | arXiv:2605.09131 | 0 | 0 | 0 | 5 | no | mixed | World-model planning variants improved parameter accuracy and tool selection, but plain ReAct was best on task fulfillment and completion with the fewest tokens (49K ... |
| S0103 | Formal-LLM: Integrating Formal Language and Natural Language for Controllable LLM-based Agents | 2024 | arXiv:2402.00798 | 0 | 1 | 0 | 4 | no | yes | Automaton-constrained planning gave 100% executable plans and higher scores than zero/few-shot planning |
| S0104 | Reason for Future, Act for Now: A Principled Framework for Autonomous LLM Agents with Provable Sample Efficiency | 2023 | arXiv:2309.17382 | 0 | 0 | 1 | 5 | no | yes | Lookahead planning with replanning (RAFA) reached 99.25% on ALFWorld and beat ToT, Reflexion and RAP in sample efficiency on Game of 24 and BlocksWorld |
| S0107 | HaReCAP: Habitual-action Grounding for Recursive Large Language Model Agents | 2026 | arXiv:2608.16447 | 0 | 0 | 0 | 6 | no | yes | Recursive plan-ahead decomposition (ReCAP) far exceeded ReAct (75% vs 22% sync, 46% vs 6% async) |
| S0114 | Enabling Intelligent Interactions between an Agent and an LLM: A Reinforcement Learning Approach | 2023 | arXiv:2306.03604 | 0 | 0 | 0 | 7 | no | depends | A learned when-to-plan policy kept success near always-ask while cutting LLM planner calls sharply, and beat hard-coded schedules on ColoredDoorKey |
| S0130 | Constraints-of-Thought: A Framework for Constrained Reasoning in Language-Model-Guided Search | 2025 | arXiv:2510.08992 | 0 | 0 | 0 | 5 | no | yes | Constraint-guided MCTS beat prompting and plain MCTS baselines on Risk planning and CAD, with smaller branching factors and lower wall-clock time than MCTS+CoT |
| S0132 | RectifyFlow: Plan Upfront, Rectify Selectively for Cost-Efficient Edge-Cloud Tool-Using Agents | 2026 | arXiv:2612.01860 | 0 | 1 | 0 | 5 | no | yes | Upfront cloud planning with selective rectification kept about 93% of cloud-only performance at about 56% lower API cost, and beat baselines (about 1.5x performance, ... |
| S0145 | Reflecting with Two Voices: A Co-Adaptive Dual-Strategy Framework for LLM-Based Agent Decision Making | 2025 | arXiv:2512.08366 | 0 | 0 | 0 | 4 | no | yes | Holistic sub-goal planning plus local reflection reached 37.3% on ALFWorld (Llama3.1-70B) vs Synapse 13.0% and TRAD 9.9%, using 3-9x fewer prompt tokens |
| S0154 | Flow: Modularized Agentic Workflow Automation | 2025 | arXiv:2501.07834 | 0 | 1 | 0 | 4 | no | yes | A modular AOV workflow with dynamic updating reached 100% success on three tasks |
| S0159 | Devil's Advocate: Anticipatory Reflection for LLM Agents | 2024 | arXiv:2405.16334 | 0 | 0 | 0 | 1 | no | yes | Anticipatory reflection reached 23.5% after seven episodes vs LATS 22.7% and Plan+Act 19.8% |
| S0161 | InterCode: Standardizing and Benchmarking Interactive Coding with Execution Feedback | 2023 | arXiv:2306.14898 | 0 | 0 | 1 | 7 | no | mixed | ReAct beat Plan & Solve on SQL (58.7 vs 49.1) but Plan & Solve beat ReAct on Bash (28.0 vs 20.5) |
| S0162 | Decomposed Prompting: A Modular Approach for Solving Complex Tasks | 2022 | arXiv:2210.02406 | 0 | 0 | 1 | 6 | no | yes | Hierarchical decomposition beat CoT, and the gap widened on longer out-of-distribution inputs |
| S0169 | GraSP: Graph-Structured Skill Compositions for LLM Agents | 2026 | arXiv:2604.17870 | 0 | 1 | 1 | 9 | **yes** | yes | Skill-graph planning with local repair beat flat skill execution and ReAct (up to +19 points), cut steps up to 41%, at 0.95x ReAct cost |
| S0171 | A Subgoal-driven Framework for Improving Long-Horizon LLM Agents | 2026 | arXiv:2603.19685 | 0 | 0 | 0 | 4 | no | yes | Online subgoal planning raised Gemini-2.5-pro success from 23.0% to 32.1% |
| S0175 | LUMINA: Long-horizon Understanding for Multi-turn Interactive Agents | 2026 | arXiv:2601.16649 | 0 | 0 | 1 | 2 | no | yes | Oracle planning consistently improved success across environments and model sizes, while state tracking and history pruning helped only in some settings |
| S0182 | Information Seeking for Robust Decision Making under Partial Observability | 2025 | arXiv:2510.01531 | 1 | 0 | 1 | 5 | no | yes | Planning with explicit information seeking beat ReAct, AdaPlanner and LLM3 replanning, especially under perturbed states |
| S0185 | BAR: A Backward Reasoning based Agent for Complex Minecraft Tasks | 2025 | arXiv:2505.14079 | 0 | 0 | 0 | 3 | no | yes | Backward-reasoning decomposition gave more accurate plans than forward CoT, Plan-and-Solve, DEPS and o1, and its plans raised the execution success of a ReAct agent ... |
| S0186 | Reasoning Capabilities of Large Language Models on Dynamic Tasks | 2025 | arXiv:2505.10543 | 0 | 1 | 0 | 5 | no | mixed | Planning and reflection prompts helped smaller models most but gave highly variable results, sometimes large drops |
| S0233 | Agent Behavior as Code: Efficient and Robust LLM Agents with Programmatic Specifications | 2026 | arXiv:2610.04824 | 0 | 1 | 1 | 10 | **yes** | yes | Program-first agents matched neural agents' accuracy, were more stable across repeated trials (smaller pass^1-to-pass^4 drop), and cost up to 7x less with up to ... |
| S0245 | Towards a Science of Scaling Agent Systems | 2025 | arXiv:2512.08296 | 1 | 0 | 1 | 11 | **yes** | depends | At matched compute, centralized decomposition helped decomposable tasks (+80.8% on Finance Agent) but multi-agent coordination hurt sequential planning (up to -70% on PlanCraft) |
| S0249 | Teams of LLM Agents can Exploit Zero-Day Vulnerabilities | 2024 | arXiv:2406.01637 | 0 | 1 | 0 | 3 | no | yes | The hierarchical planner with expert sub-agents reached 42% pass@5 vs much lower for a flat agent without the description |

C = matched compute (C flag or Q2 = 2); R = repeated-run reliability (R flag or Q3 = 2); H = task length/difficulty varied (H flag or Q4 = 2). The full extraction (strategies, models, benchmark, metric, finding, condition) is in `quality.csv` and `evidence_matrix_snowball.csv`.

## Novelty check: matched compute + repeated-run reliability + a spend-matched sampling control
**No included snowball study combines all three.** None of the 38 compares planning strategies at matched compute, measures run-to-run reliability, and includes a sampling baseline at the same spend.
- Matched compute (C = 1) in 4 studies, none of which has repeated runs (R = 0):
  - **S0071 Tree Search for LM Agents** comes closest. On a 200-task VisualWebArena subset it compares best-first tree search with **best-of-n trajectory re-ranking at about equal inference compute** (search budget c = 5 vs n = 5), so it is a spend-matched sampling control. However, it is a single run with no variance, and its Qtotal is 5, so it is not core.
  - S0245 Towards a Science of Scaling Agent Systems: single agent vs multi-agent architectures at matched total iterations/tokens. Its independent-agent condition only concatenates outputs, with no voting or best-of-n. Bootstrap CIs are over instances, and there are no repeated runs.
  - S0084 HyperMCTS: MCTS variants at the same rollout budget and branching. No repeated runs and no sampling control.
  - S0182 InfoSeeker: methods compared under a fixed 1-minute wall-clock budget per trial. No repeated runs and no sampling control.
- Repeated runs (R = 1) in 12 studies, none at matched compute. S0088 (MAKER) uses per-step voting, which is sampling, together with two independent runs, but it does not compare against a spend-matched alternative. S0233 (ABC agent) reports pass^k reliability against a model- and harness-matched agent, but cost is not matched.
- So the paper's novelty claim still holds after snowballing. S0071 should be cited as the nearest precedent for a compute-matched sampling (best-of-n) control in web agents, and S0245 as matched-compute evidence on multi-agent decomposition.

## Borderline decisions (single reader; suggest a second look)
- **Included, but only via ablations or the I3 second clause**: S0052 WebPilot (planner ablation on a self-selected success subset), S0082 Mobile-Agent-v2 (planning-agent ablation), S0088 MAKER (mostly analytic scaling of decomposition and voting on Towers of Hanoi; the LLM executes a given algorithm), S0175 LUMINA (oracle planning intervention), S0162 Decomposed Prompting (symbolic and multi-hop QA tasks), S0130 Constraints-of-Thought (Risk game plus math QA), S0114 When2Ask (MiniGrid plus Habitat; partly embodied), S0182 InfoSeeker (mostly simulated robotic tasks, plus TravelPlanner).
- **Excluded under the strict I3 rule** ("new method vs non-planning baselines only does not count"): S0081 Agent S (hierarchical vs flat OSWorld baseline; the ablations remove knowledge sources, not the hierarchy), S0012 WorldCoder (ReAct is the only LLM baseline; the planner is classical), S0023 Agentless (the agent comparison uses leaderboard numbers). The main review's readers may have included similar cases, so these three are the most likely to change on a second reading.
