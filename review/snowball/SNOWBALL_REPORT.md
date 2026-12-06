# Citation snowballing, round 1 (reviewer comment A6)

Date: 4 Dec 2026. Protocol source: SEARCH_PROTOCOL.md ("Other methods: backward/forward citation searching of included studies").

## Method
- Seeds: the 70 core studies (`../core_set.csv`). All 70 resolved in Semantic Scholar (arXiv id, or DOI for 3 non-arXiv seeds; `arXiv:2608.26086` for the arXiv DOI).
- Source: Semantic Scholar Graph API, no key, `/paper/{id}/references` (backward) and `/paper/{id}/citations` (forward), fields `title,abstract,year,externalIds,venue`, limit 1000 per page, at most 1 request/s, back-off on 429 (34 retries logged in `fetch.log`). Raw responses: `raw/<rid>_<references|citations>.json` (140 files).
- Deduplication: the same keys as `sr_dedupe.py` (DOI, arXiv id without version, normalised title), first among the candidates, then against `../records.jsonl` (the 1,390 database records).
- Window: year >= 2021 (protocol: 1 Jan 2021 to search date). Where S2 gave no year, the year was inferred from the arXiv id; records with no year and no arXiv id were dropped (counted below). No record that passed the concept filter is from 2021, so a >= 2022 window gives the same result.
- Concept filter: the same three blocks as the database search, A (LLM terms) AND B (plan, plans, planning, planner, planners, replanning, decomposition) AND C (agent(s), long-horizon, multi-step), applied by regex to title + abstract. The database search required B in the title; here B was allowed in the title or abstract, which is looser. The count under the strict rule (B in title) is also given.
- Screening: title/abstract only, against `../screening/CRITERIA.txt` (I1-I4, E1-E5; unsure = cannot decide from the abstract; between include and unsure, include). One decision, code and reason per record. No full-text assessment or quality scoring.
- Scripts (run in order): `sr_snowball_fetch.py`, `sr_snowball_pool.py`, then the screening decisions in `screen_decisions.txt`, then `sr_snowball_finalize.py`.

## Counts
| Step | n |
|---|---|
| Seeds (core studies), all resolved in S2 | 70 |
| Reference rows (backward) | 2,833 |
| Citation rows (forward) | 1,358 |
| Total rows | 4,191 |
| Unique candidates after deduplication among themselves | 3,311 |
| Already in records.jsonl (database search) | 204 |
| New records | 3,107 |
| Removed by the window: before 2021 / no year | 385 / 489 |
| New records in the window (>= 2021) | 2,233 |
| Passed the concept filter A AND B AND C (title + abstract) | **254** |
| (strict rule, B in title as in the database search) | (4) |
| Screened on title/abstract | 254 |
| Include | 10 |
| Unsure | 34 |
| Exclude | 210 (E1 37, E2 25, E3 21, E4 113, E5 14) |
| Go to full text (include + unsure) | 44 |

Seeds with no S2 references: 6. Seeds with no S2 citations: 20 (mostly 2026 preprints). Of the 2,233 records in the window, 172 had no abstract in S2, so the filter could only use their titles.

Files: `candidates.csv` (all 3,107 new records with filter flags and the seeds that link to them), `to_screen.jsonl` (the 254), `screen_snowball.csv` (rid_new,title,year,id,decision,code,reason), `pool_counts.json`, `known_studies.json`.

Note: S0050 and S0189 are two S2 entries for the same paper (WALL-E 2.0). Both were excluded (E4).

## Recovery of the 6 known studies the database search missed
| Known study | In snowball pool? | Result |
|---|---|---|
| ReflAct (2505.15182) | yes, via 5 seeds | **recovered**: passed the filter, S0006, include |
| ReAct (2210.03629) | yes, cited by 42 of the 70 seeds | lost at the concept filter: the abstract has no block C term (agent, long-horizon, multi-step) |
| tau-bench (2406.12045) | yes, via 7 seeds | lost at the concept filter: the abstract says "language agents" and has no block A or block B term |
| NATURAL PLAN (2406.04520) | yes, via 1 seed | lost at the concept filter: the abstract has no block C term |
| To CoT or not to CoT (2409.12183) | no | no seed cites it and it cites no seed in S2 |
| AgencyBench | no | no seed cites it and it cites no seed in S2 |

After one round, 1 of the 6 is recovered (known-study recall 12/17 with the database search). 4 of the 6 are in the citation network. 3 of those 4 are lost only because the same concept blocks are applied. Without the concept filter, 14/17 would reach screening. The cost is about 2,200 more records to screen. The known studies miss the filter for the same reason the database search missed them: their abstracts do not use the block terms.

## Limitations
This is one round of snowballing (backward and forward from the 70 core studies only, not from all 209 included studies), and it relies on Semantic Scholar's citation graph. That graph is incomplete for the many 2026 preprints in the seed set: 20 seeds have no recorded citations and 6 have no recorded references. Applying the database search's concept blocks to the candidates keeps the method consistent and the workload manageable. However, it removes relevant studies whose abstracts do not use the block terms; ReAct, tau-bench and NATURAL PLAN show this. Records with no S2 abstract were filtered on their titles only. Title/abstract screening in this step was done by a single AI screener (Claude Opus) without a second independent screener, so no agreement statistic is available. The 44 include/unsure records have not yet been assessed in full text or scored for quality.
