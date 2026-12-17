# Human check of the AI screening (about 2 hours)

**Why:** Springer's AI policy says AI must not replace the researcher's judgement. A reviewer will ask
"did a human check the AI screening?". This check answers that with one number (Cohen's kappa).

## Fast way (recommended): SCREEN-TOOL.html
1. Double-click `SCREEN-TOOL.html` (opens in your browser, works offline). Type your name, Start.
2. Read the criteria on the right once. For each paper press one key: **I** include, **U** unsure,
   **1-5** exclude E1-E5. It moves to the next paper by itself. Answers save in the browser; stop any time.
3. At the end click **Export CSV** -> `HUMAN_CHECK_<name>.csv`. Tell Claude "human check done".
   Claude runs `python human_check.py score HUMAN_CHECK_<name>.csv`.
   The Dr can use the same file with his own name -> two raters can be compared.

## Excel way (old)
1. Open `HUMAN_CHECK_sheet.csv` in Excel. It has 100 papers (title + abstract), in random order.
   The AI's decision is hidden. **Do not open `_key_do_not_open.csv`.**
2. Read `../screening/CRITERIA.txt` once (1 page). Use the same rules the AI used.
3. For each row, fill:
   - `decision`: `include`, `exclude` or `unsure` (unsure = the abstract is not enough to decide)
   - `code`: `I` for include/unsure, or `E1`–`E5` for exclude
   - `note`: optional
4. Save as CSV (same name, same format).
5. Tell Claude "human check done". Claude runs `python human_check.py score` and puts the numbers
   into the paper (Section "Use of AI tools" and the Limitations section).

If the Dr does it too (or does half), save a copy of the sheet with a different name, for example
`HUMAN_CHECK_sheet_Dr.csv`, so the two people's decisions can also be compared.
