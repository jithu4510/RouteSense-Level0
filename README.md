# RouteSense — Level 0 (Foundation and Dataset Preparation)

Level 0 prepares, audits, cleans, and evaluates **synthetic** delivery records (`random_seed = 42`) for Asha's pickup-time ETA rule. No ML models, automation, or web applications are built in Level 0.

> **Important:** All records in `raw/` are **synthetic**. Findings verify whether our data-preparation and evaluation method recovers invented delays — **not** how reliable a real delivery service is.

## Repository Structure
- `raw/` — Immutable original files (`deliveries_raw.csv`, `estimates_raw.csv`, `followup_report.csv`, `original_notes.md`, `checksums.sha256`). Protected by `.gitattributes` (`raw/** -text`) so Git line-ending conversion cannot break SHA-256 checksums.
- `working_copy/` — One-shot script (`pipeline.py`), executed notebook (`analysis.ipynb`), row-preserved cleaned tables (`deliveries_cleaned.csv`, `estimates_cleaned.csv`), and delivery-level metrics view (`delivery_metrics_view.csv`).
- `tests/test_routesense.py` — Automated pytest checks.
- `final/` — `summary_report.md`, `metrics_summary.json`, `corrections_log.csv`, `concerns_register.csv`, and 5 hand-check worksheets in `final/hand_checks/`.
- `guide.md`, `facts.md`, `video_evidence.md`, `prompts.md`, `requirements.txt`.

## Exact Reproduction Steps (Windows PowerShell)

1. **Create and activate a Python 3.12 virtual environment**
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
   *(If `py` is not on PATH, use the full path to Python 3.12.)*

2. **Verify immutable raw file checksums**
   ```powershell
   .\.venv\Scripts\python.exe working_copy/pipeline.py verify-raw
   ```
   Expected output: `OK: All raw/ SHA-256 checksums match.`

3. **Run the one-shot cleaning and analysis script**
   ```powershell
   .\.venv\Scripts\python.exe working_copy/pipeline.py run
   ```
   Expected primary output:
   `Primary metrics (n=88): mean=+5.90 min, MAE=7.15 min, SD=9.74 min, within ±5 min=62.5%`
   Exact numbers are written to `final/metrics_summary.json` and `final/summary_report.md`.

4. **Run the test suite**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_routesense.py -v
   ```
   Expected output: `11 passed`.

5. **Execute the notebook from a clean kernel**
   ```powershell
   .\.venv\Scripts\python.exe -c "import nbformat; from nbclient import NotebookClient; nb = nbformat.read('working_copy/analysis.ipynb', as_version=4); NotebookClient(nb, timeout=120, kernel_name='python3').execute(); nbformat.write(nb, 'working_copy/analysis.ipynb'); print('NOTEBOOK EXECUTED OK')"
   ```
   *(Uses `nbclient` directly; on systems where Windows Application Control blocks `turbohtml`, `nbconvert` fails on import even though `nbclient` runs cleanly.)*

## How to Check One Delivery by ID

Run the lookup command with any `delivery_id` (for example `DEL-0001`, `DEL-0003`, `DEL-0004`, `DEL-0011`, or `DEL-0020`):

```powershell
.\.venv\Scripts\python.exe working_copy/pipeline.py lookup --delivery-id DEL-0001
```

This prints the exact records from:
1. `raw/deliveries_raw.csv`
2. `raw/estimates_raw.csv`
3. `raw/followup_report.csv` (if referenced)
4. `working_copy/deliveries_cleaned.csv`
5. `working_copy/estimates_cleaned.csv`
6. `final/corrections_log.csv` (if modified/resolved/excluded)

Compare the printed values manually against the matching worksheet in `final/hand_checks/`.

## Git / Fresh-Clone Reproduction Status
- **Git commit and fresh-clone check:** **NOT RUN** (user is uploading via the GitHub website without local Git). `.gitattributes` (`raw/** -text`) is included so GitHub preserves raw line endings.
- **Workaround verified locally:** Running `verify-raw`, `run`, `pytest`, and clean-kernel `nbclient` notebook execution all succeed from this folder.

## Stop 2 Change Tests (Completed)
- Unedited timestamped predictions (**drafted by Claude and reviewed by the user**): `working_copy/predictions_stop2.md`
- Re-run all 5 isolated change tests (a)–(e):
  ```powershell
  .\.venv\Scripts\python.exe working_copy/run_change_tests.py
  ```
- Comparison report (predictions vs. actuals, surprises, advice check): `final/change_tests_report.md`
- **Key mismatch in Test (d):** Shifting Busy Market `arrival_at` `−5 min` was predicted to push `within ±5 min` *"likely up"*, but actual `within ±5 min` went **down** (`55/88 = 62.50% → 54/88 = 61.36%`; Busy Market `24/49 → 23/49`; Peak `28/47 → 24/47`; Off-peak `27/41 → 30/41`) because `8` slightly-early trips (`-4` to `-1`) moved past `-5` while `7` late trips (`+6` to `+10`) moved into `[-5, +5]`.
- Raw JSON results and isolated copies: `working_copy/change_tests/` (`raw/` remains untouched).
