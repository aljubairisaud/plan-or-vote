**Easiest:** open **http://localhost:8628/** (Claude starts it), type your name, answer. Every answer is saved to disk at once
(`round2/answers/hc2_<name>.json`); refresh is safe. When finished just tell Claude "round 2 done" - no export needed
(Claude runs `python -I answers_to_csv.py <name>` then the score command below).

# Human check — round 2 (40 papers, about 40 minutes)

New papers you have not seen. The AI's decision is hidden. Do not open `_key_do_not_open.csv`.

1. Double-click `SCREEN-TOOL-round2.html`, type your name, Start.
2. Read the criteria on the right once.
3. For each paper, one key:
   - **I** = it might meet the criteria → goes to full text
   - **1–5** = clearly excluded (E1–E5)
   - **U** only if you truly cannot tell (counts as I)
4. Take about 1 minute per paper. Stop and come back any time (answers are saved in the browser).
5. Click **Export CSV** → `HUMAN_CHECK2_<name>.csv`, put it in this folder, tell Claude "round 2 done".

Claude scores it with `python human_check.py score round2/HUMAN_CHECK2_<name>.csv --round2`.
Round 1 (100 papers, kappa 0.12) stays in the paper; round 2 is reported next to it.
