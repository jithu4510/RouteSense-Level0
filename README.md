# RouteSense — Level 0 (Foundation and Dataset Preparation)

Level 0 prepares, audits, cleans, and evaluates **synthetic** delivery records (`random_seed = 42`) for Asha's pickup-time ETA rule. No ML models, automation, or web applications are built in Level 0.

> **Important:** All records in `raw/` are **synthetic**. Findings verify whether our data-preparation and evaluation method recovers invented delays — **not** how reliable a real delivery service is.

## Repository Structure
- `raw/` — Original files, never edited (`deliveries_raw.csv`, `estimates_raw.csv`, `followup_report.csv`, `original_notes.md`, `checksums.sha256`). `.gitattributes` (`raw/** -text`) stops Git line-ending conversion from breaking the SHA-256 checksums.
- `working_copy/` — Pipeline (`pipeline.py`), executed notebook (`analysis.ipynb`), cleaned tables (`deliveries_cleaned.csv`, `estimates_cleaned.csv`), metrics view (`delivery_metrics_view.csv`), predictions (`predictions_stop2.md`), change-test script (`run_change_tests.py`) and isolated copies (`change_tests/`).
- `tests/test_routesense.py` — Automated pytest checks.
- `final/` — `summary_report.md`, `metrics_summary.json`, `corrections_log.csv`, `concerns_register.csv`, `change_tests_report.md`, `verification_matrix.md` (official tasks mapped to evidence), and 5 worksheets in `hand_checks/`.
- `guide.md`, `facts.md`, `video_evidence.md`, `prompts.md`, `requirements.txt`.

## Exact Reproduction Steps (Windows PowerShell)

Extract the ZIP, then open a terminal inside the `RouteSense-Level0-main` folder.

1. **Create a Python 3.12 virtual environment and install the requirements**
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
   *(If `py` is not on PATH, use the full path to Python 3.12.)*

2. **Verify raw file checksums**
   ```powershell
   .\.venv\Scripts\python.exe working_copy/pipeline.py verify-raw
   ```
   Expected output: `OK: All raw/ SHA-256 checksums match.`

3. **Run the cleaning and analysis script**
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
   Expected output: `12 passed`.

5. **Execute the notebook from a clean kernel** (this overwrites `working_copy/analysis.ipynb` with the new outputs)
   ```powershell
   .\.venv\Scripts\python.exe -c "import nbformat; from nbclient import NotebookClient; nb = nbformat.read('working_copy/analysis.ipynb', as_version=4); NotebookClient(nb, timeout=120, kernel_name='python3').execute(); nbformat.write(nb, 'working_copy/analysis.ipynb'); print('NOTEBOOK EXECUTED OK')"
   ```
   Expected output: `NOTEBOOK EXECUTED OK`.
   *(Uses `nbclient` directly because Windows Application Control blocked a `turbohtml` DLL during `nbconvert` on the development machine. On this Windows machine, the command printed `NOTEBOOK EXECUTED OK` with all 7 code cells executed and no cell errors, but the process exited non-zero during Windows shutdown.)*

## How to Check One Delivery by ID

Run the lookup command with any `delivery_id` (for example `DEL-0001`, `DEL-0003`, `DEL-0004`, `DEL-0011`, or `DEL-0020`):

```powershell
.\.venv\Scripts\python.exe working_copy/pipeline.py lookup --delivery-id DEL-0001
```

This prints the matching records from:
1. `raw/deliveries_raw.csv`
2. `raw/estimates_raw.csv`
3. `raw/followup_report.csv` (if referenced)
4. `working_copy/deliveries_cleaned.csv`
5. `working_copy/estimates_cleaned.csv`
6. `final/corrections_log.csv` (if modified, resolved or excluded)

Compare the printed values with the worksheet in `final/hand_checks/` for the same delivery ID. For example, `DEL-0001` is in `hand_check_01.md`.

## Change Tests (Completed)
- Timestamped predictions, **drafted by Claude and reviewed by the user**: `working_copy/predictions_stop2.md`
- Re-run all 5 isolated change tests (a)–(e):
  ```powershell
  .\.venv\Scripts\python.exe working_copy/run_change_tests.py
  ```
  The output is long JSON. Success includes: `All 5 change tests completed on isolated copies. Raw checksums verified untouched.`
- Predictions compared with actual results: `final/change_tests_report.md`
- **Key mismatch in Test (d):** Shifting Busy Market `arrival_at` by `−5 min` was predicted to make `within ±5 min` *likely go up*, but it went **down** (`55/88 = 62.50% → 54/88 = 61.36%`; Busy Market `24/49 → 23/49`; Peak `28/47 → 24/47`; Off-peak `27/41 → 30/41`). `8` slightly early trips (`-4` to `-1`) moved past `-5`, while `7` late trips (`+6` to `+10`) moved into `[-5, +5]`.
- JSON results and isolated copies: `working_copy/change_tests/` (`raw/` is not modified).

## Reproduction Status
- **Git commit and fresh-clone check:** **NOT RUN** (files were uploaded through the GitHub website without local Git).
- **ZIP download check:** raw checksums, the pipeline, the notebook, the `DEL-0001` lookup and the change tests passed. Tests were 10 of 11 because `.gitattributes` was missing from the upload.
- **Rerun after adding `.gitattributes`:** a fresh ZIP download passed 11 of 11 tests. A 12th test (report table alignment) was added afterwards, and all 12 pass.
