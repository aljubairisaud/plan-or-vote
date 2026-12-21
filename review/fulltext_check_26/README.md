# Author full-text check of 26 AI-excluded records (21 December 2026)

**Why:** the blind human re-screen (`../human_check/`, n = 100, κ = 0.12) forwarded 58 records; the AI had excluded 26 of them at title/abstract.
These 26 were assessed in full text against the original full-text criteria (`../screening/` and the paper's Appendix B: I1–I5, E1–E6).
The original blinded screening decisions and agreement statistics are not changed.

**Result:** 4 included (R0510, R0530, R0804, R1247), 16 excluded (E1 1; E2 2; E3 1; E4 9; E5 3), 1 withdrawn by its authors (R0598, arXiv v2), 5 not retrieved (paywalled or blocked: R0941, R1081, R1214, R1226, R1297).
Review totals after the check: 251 studies (213 database + 38 snowballing), core set 79 (R0510 added).

| File | Content |
|---|---|
| `FULLTEXT_CHECK_26_FINAL.csv` | Final decision, code and justification (quote + section) for each record |
| `Saud_Full_Text_Check_26_completed.pdf` | The same as a completed worksheet |
| `evidence_matrix_ft26.csv` | Evidence-matrix rows (C/R/H, Q1–Q6, extraction) for the 4 included studies |
| `quality_extraction_ft26.csv` | Quality scores and extraction for the candidates |
| `ai_drafts/` | AI-assisted drafts (three independent readers) that the author checked; kept for transparency |
| `fetch_log.csv`, `../sr_fulltext_fetch_26.py`, `fetch_extra.py`, `find_versions.py` | Retrieval of full texts and other versions (arXiv, CEUR, MDPI) |
| `check_withdrawn.py` | Checks all 230 included arXiv studies for withdrawal (none found) |
| `review_stats.py` | Recomputes every review number in the paper; `--with-ft26` adds the 4 studies |

Process: full texts were retrieved (other versions checked); AI readers drafted a decision with a verbatim quote, and every quote was located in the full text; the first author made the final decision for each record. Full texts are not released (copyright).
