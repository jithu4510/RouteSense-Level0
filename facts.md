# Verified Facts Sheet — RouteSense Level 0

*Prepared as verified factual inputs for the user's own written technical document. All figures trace to `raw/`, `working_copy/`, and `final/` outputs generated with fixed seed `42`.*

## Objective
- Answer whether Asha's customers can rely on her **first ETA** quoted at pickup in minutes (reliability threshold: **±5 minutes**) and identify what to keep, change, or investigate.
- Scope is strictly **Level 0 (Official Tasks 1–7)**: dataset design, message tracing, data-quality auditing, cleaning with audit trail, descriptive accuracy evaluation, and (after Stop 2) change tests. No ML models, automation, or web application.
- **Synthetic-data caveat:** All data are **synthetic** (`random_seed = 42`). Results show whether the method recovers **invented delays**, **not** how reliable a real delivery service is.

## Approach
- Split raw data into two relational CSV tables linked by `delivery_id` so delivery outcomes are never repeated on message rows:
  - `raw/deliveries_raw.csv` (`110` rows, `DR-0001`–`DR-0110`, `DEL-0001`–`DEL-0110`)
  - `raw/estimates_raw.csv` (`114` rows, `ER-0001`–`ER-0114`)
- Additional immutable raw files: `raw/followup_report.csv` (`2` entries: `FU-001`, `FU-002`), `raw/original_notes.md`, and `raw/checksums.sha256`.
- Line-ending protection: `.gitattributes` contains `raw/** -text`.
- Every raw row is preserved in `working_copy/deliveries_cleaned.csv` and `working_copy/estimates_cleaned.csv` with `row_status` (`VALID`, `CONFIRMED_ERROR`, `UNCERTAIN`), `status_reason`, `case_group`, and `include_in_metrics`.
- Error definition: `error_min = actual_duration_min - quoted_first_estimate_min` (quoted whole-minute ETA converted to minutes, never `formula_estimate_min_raw`; mid-trip updates never replace the first estimate).

## Technical Decisions
- **Pickup-time ETA formula:** `formula_estimate_min_raw = (distance_km / assumed_speed_kmh) * 60 + handover_min + peak_allowance_min`; bicycle = `12 km/h`, scooter = `20 km/h`, handover = `4 min`, peak (`[12:00, 14:00)` and `[17:00, 20:00)` on `pickup_at`) = `+6 min`, rounded half-up (`decimal.ROUND_HALF_UP`) to nearest whole minute.
- **Exact actual duration formula (random trips `DEL-0033`–`DEL-0110`, seed `42`, untuned):**
  - `baseline_actual_min = (distance_km / assumed_speed_kmh) * 60 + handover_min + peak_allowance_min = formula_estimate_min_raw`
  - `raw_actual_min = baseline_actual_min + sum(drawn_delay_offsets)`
  - `actual_duration_min = max(2, round_half_up(raw_actual_min))` (`0` trips hit the 2-min floor)
  - `arrival_at = pickup_at + actual_duration_min minutes`
- **Delay model (independent draws, untuned):**
  - `base_pace`: all, 100%, `U(−6, +6)` → expected `0.000 min`
  - `early_handoff`: all, 25%, `U(−3, −1)` → expected `−0.500 min`
  - `handover_wait`: all, 30%, `U(+2, +8)` → expected `+1.500 min`
  - `offpeak_bonus`: off-peak, 30%, `U(−5, −1)` → expected `−0.900 min`
  - `peak_congestion`: peak, 35%, `U(+2, +9)` → expected `+1.925 min`
  - `busy_market_friction`: Busy Market, 45%, `U(+2, +10)` → expected `+2.700 min`
  - `college_area_friction`: College Area, 20%, `U(+1, +5)` → expected `+0.600 min`
  - `rare_disruption`: all, 5%, `U(+10, +25)` → expected `+0.875 min`
- **Expected average offsets built into each group (vs. `formula_estimate_min_raw`):**
  - College Area | Off-peak: `+1.575 min`
  - College Area | Peak: `+4.400 min`
  - Busy Market | Off-peak: `+3.675 min`
  - Busy Market | Peak: `+6.500 min`
  - Random-only weighted marginals (`n = 78`): overall `+4.380 min`, College Area `+3.116 min`, Busy Market `+5.307 min`, Peak `+5.641 min`, Off-peak `+2.749 min`.
- **Classification rules:**
  - Exact re-upload: matches earlier row on every column except `raw_row_id` → `CONFIRMED_ERROR`, excluded.
  - Conflicting duplicate ID (`delivery_id` or `estimate_id`): differs on ≥1 column other than `raw_row_id` → **every row involved (incl. first)** marked `UNCERTAIN`, excluded.
  - Multiple `"initial"` ETAs with different `estimate_id` → **all** marked `UNCERTAIN`, excluded.
  - ETA timestamp sanity: `"well after"` pickup defined as `made_at > pickup_at + 5 min`. Before pickup or `>5 min` after pickup → `UNCERTAIN`; `made_at > arrival_at` or `recorded_at < made_at` → `CONFIRMED_ERROR`.
  - `unfinished` and `cancelled` rows are checked by the same rules (not auto-`VALID`); `unfinished` with `arrival_at` (`DEL-0014`) → `UNCERTAIN`; `cancelled` with `recorded_at < made_at` (`DEL-0021`) → `CONFIRMED_ERROR`.
  - Very long trip (`DEL-0011`, `82 min` actual, `+60 min` error): **kept** in primary metrics; sensitivity reported without it.
  - Standard deviation: sample SD (`ddof=1`).

## Implementation
- `working_copy/pipeline.py` (Python 3.12 stdlib only; one-shot CLI: `generate-raw`, `verify-raw`, `run`, `lookup`, `check-stop2`).
- `working_copy/run_change_tests.py` (runs Stop 2 change tests a–e on separate isolated copies of `raw/` without modifying `raw/` or `working_copy/predictions_stop2.md`).
- `working_copy/analysis.ipynb` (pandas + matplotlib independent check, executed from clean kernel via `nbclient`).
- `tests/test_routesense.py` (12 pytest checks; all pass).
- `final/corrections_log.csv` (3 audit rows: `ER-0010` exact re-upload exclusion; `DR-0006` and `DR-0007` follow-up resolution via `FU-001`).
- `final/concerns_register.csv` (17 concerns, `C-01`–`C-17`).
- `final/hand_checks/hand_check_01.md`–`05.md` (`DEL-0001`, `DEL-0003`, `DEL-0004`, `DEL-0011`, `DEL-0020`).
- `DEL-0003` timeline logged in `final/metrics_summary.json` and `final/summary_report.md`.
- Note on `pipeline.py`: one-shot script only, not automated/scheduled ingestion (honoring L0 scope).

## Experiments
- **Stop 2 change tests (a)–(e):** **COMPLETED** on separate isolated copies under `working_copy/change_tests/`; unedited timestamped predictions (**drafted by Claude and reviewed by the user**) saved at `working_copy/predictions_stop2.md` (`2026-12-29T16:13:15+05:30`); full comparison in `final/change_tests_report.md` and `working_copy/change_tests/change_test_results.json`. `raw/` checksums verified untouched before and after.
  - **Test (a)** (`DEL-0001` `EST-0001`: `20 → 15 min`, arrival fixed): error `+5 → +10`, `n=88`, mean `+5.9545`, MAE `7.2045`, SD `9.7461`, within ±5 `54/88 (61.36%)`; College `+3.5385` / `5.0256` / `30/39`; Off-peak `+4.7073` / `6.2195` / `26/41`. Matched prediction.
  - **Test (b)** (`DEL-0002` `EST-0002`: `20 minutes → 1200 seconds`): error stays `-2`; all metrics identical to baseline; unit conversion logged (`UNIT_STANDARDIZATION`). Matched prediction.
  - **Test (c)** (exact copy of `ER-0011` appended as `ER-0115`): ETA rows `114 → 115`; `ER-0115` flagged `CONFIRMED_ERROR` and excluded; all metrics identical to baseline. Matched prediction.
  - **Test (d)** (`arrival_at` `−5 min` for all `49` included Busy Market trips): `n=88` (`0` newly excluded); Busy mean `+7.8776 → +2.8776`, Busy SD unchanged (`11.2039`); overall mean `+5.8977 → +3.1136`; College unchanged; MAE down (`7.1477 → 6.0909`). **Mismatch/surprise:** within ±5 went **down** (`55/88 = 62.50% → 54/88 = 61.36%`; Busy Market `24/49 → 23/49`; Peak `28/47 → 24/47`; Off-peak `27/41 → 30/41`) because `8` slightly-early trips (`-4` to `-1`) moved past `-5` while `7` late trips (`+6` to `+10`) moved inside `[-5, +5]`.
  - **Test (e)** (row order shuffled in both raw CSV copies, seed `999`, headers kept): all metrics and `delivery_id` statuses identical; on `DEL-0008`'s identical pair, flagged `raw_row_id` flipped from `ER-0010` to `ER-0009`. Matched prediction.

## Results
- **Raw counts:** `110` delivery rows (`110` unique `delivery_id`s), `114` estimate rows, `2` follow-up entries.
- **Delivery row accounting:** `completed_valid = 88` (included), `unfinished_valid = 5`, `cancelled_valid = 5`, `confirmed_error = 4`, `unresolved = 8`.
- **Estimate row accounting:** `initial_valid = 101`, `update_revision = 1`, `exact_reupload = 1`, `conflicting_duplicate_id = 2`, `multiple_initial_etas = 2`, `eta_timing_uncertain = 3`, `timestamp_error = 3`, `missing_or_invalid_estimate = 1`.
- **Primary metrics (keeps `DEL-0011`, `n = 88`):** mean signed error `+5.8977 min`, MAE `7.1477 min`, SD `9.7368 min`, median `+4.0 min`, min `−9.0 min`, max `+60.0 min`, within ±5 min `62.50%` (`55/88`), early `18`, on-time `5`, late `65`.
- **Sensitivity (without `DEL-0011`, `n = 87`):** mean `+5.2759 min`, MAE `6.5402 min`, SD `7.8410 min`, median `+4.0 min`, min `−9.0 min`, max `+40.0 min`, within ±5 min `63.22%` (`55/87`).
- **By area (primary):**
  - College Area (`n = 39`): mean `+3.4103 min`, MAE `4.8974 min`, SD `6.8622 min`, within ±5 min `79.49%` (`31/39`).
  - Busy Market (`n = 49`): mean `+7.8776 min`, MAE `8.9388 min`, SD `11.2039 min`, within ±5 min `48.98%` (`24/49`).
- **Peak vs. off-peak (primary):**
  - Peak (`n = 47`): mean `+7.0426 min`, MAE `8.0638 min`, SD `10.9722 min`, within ±5 min `59.57%` (`28/47`).
  - Off-peak (`n = 41`): mean `+4.5854 min`, MAE `6.0976 min`, SD `8.0280 min`, within ±5 min `65.85%` (`27/41`).
- **By delivery method (primary, supporting):**
  - `bicycle` (`n = 40`): mean `+5.5000 min`, MAE `6.7500 min`, SD `7.5447 min`, within ±5 min `62.50%` (`25/40`).
  - `scooter` (`n = 48`): mean `+6.2292 min`, MAE `7.4792 min`, SD `11.3142 min`, within ±5 min `62.50%` (`30/48`).
- **Random-only subset (`DEL-0033`–`DEL-0110`, `n = 78`) vs. built-in expected offsets:**
  - College Area | Off-peak (`n = 15`): empirical `+2.6000 min` vs. expected `+1.575 min`.
  - College Area | Peak (`n = 18`): empirical `+4.6667 min` vs. expected `+4.400 min`.
  - Busy Market | Off-peak (`n = 19`): empirical `+7.1053 min` vs. expected `+3.675 min` (includes one `+40 min` outlier).
  - Busy Market | Peak (`n = 26`): empirical `+6.8462 min` vs. expected `+6.500 min`.
- **Follow-up report outcome:** `FU-001` settled near-identical pair `DEL-0006`/`DEL-0007` as `VALID`; `FU-002` left `DEL-0012` `UNCERTAIN` (`unresolved`).
- **Hand-checks:** `5/5` worksheets verified matching code outputs.

## Challenges
- `nbconvert` CLI failed on Windows because `turbohtml._html` DLL was blocked by Windows Application Control policy; worked around cleanly using `nbclient.NotebookClient` directly (no `turbohtml` dependency).
- Sandbox blocks writing to `~/.ipython`; resolved for sandboxed execution by setting `IPYTHONDIR`, `JUPYTER_RUNTIME_DIR`, `JUPYTER_CONFIG_DIR`, and `MPLCONFIGDIR` to a scratch directory.
- `git` binary was not found inside the sandboxed environment; **Git commit and fresh-clone verification: NOT RUN** (files are prepared for upload via the GitHub website without local Git).

## Limitations
- **Synthetic data:** Demonstrates pipeline correctness on invented delays (`seed = 42`), **not** real-world courier reliability.
- **Small sample sizes:** Cell counts (`n = 15` to `26` in random-only Area × Peak cells) produce noticeable sampling variance, especially with a 5% rare-disruption tail (`+10` to `+25 min`).
- **Unresolved records:** `8` deliveries (`DEL-0012`, `DEL-0013`, `DEL-0014`, `DEL-0015`, `DEL-0016`, `DEL-0019`, `DEL-0020`, `DEL-0032`) could not be scored; if missingness correlates with delay severity, excluded trips could bias results.
- **Fixed scenario rows:** `DEL-0001`–`DEL-0032` include deliberate showcase/edge-case scenarios (not randomly sampled), which is why expected-offset comparisons isolate `DEL-0033`–`DEL-0110`.
- **No ML/real-time traffic:** L0 evaluates Asha's rule-based pickup quote only.

## Reproducibility
- Python `3.12.10` with pinned dependencies in `requirements.txt`.
- Fixed seed `42` in `working_copy/pipeline.py`; explicit LF UTF-8 writes; `.gitattributes` sets `raw/** -text`.
- Raw checksums in `raw/checksums.sha256` verified before and after pipeline execution (`pipeline.py verify-raw` and `pytest`).
- **Git commit and fresh-clone README reproduction:** **NOT RUN** (uploading via the GitHub website without local Git).

## References
- Official RouteSense Level 0 brief & Tasks 1–7 (provided in user prompt).
- Python packages: `pandas==3.1.2`, `numpy==2.6.0`, `matplotlib==3.11.2`, `pytest==9.2.0`, `nbformat==5.11.1`, `nbclient==0.11.0`, `ipykernel==7.4.0` (see `requirements.txt`).
- **AI use disclosure:** Built interactively with Antigravity (AI coding assistant; Gemini Helium High) under user-specified constraints, two stop gates (Stop 1 plan approval + revisions; Stop 2 pending predictions), and independent verification scripts/tests. Prompts and approvals are logged in `prompts.md`.
