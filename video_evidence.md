# Video Evidence Index — RouteSense Level 0 (No Script)

Target length: 10–15 minutes, camera-facing walkthrough. This file lists **only** files, row/delivery/estimate IDs, and commands to show on screen.

## 1. One Delivery From Raw Row to Final Result
Primary showcase option A (**mid-trip ETA update + full timeline**): `DEL-0003`
- `raw/deliveries_raw.csv` → `raw_row_id = DR-0003`, `delivery_id = DEL-0003` (`pickup_at = 2026-12-10T17:15:00`, `arrival_at = 2026-12-10T17:48:00`, `distance_km = 4.00`, `is_peak = True`)
- `raw/estimates_raw.csv` → `ER-0003` (`EST-0003A`, `initial`, `22 minutes`) and `ER-0004` (`EST-0003B`, `update`, `31 minutes`)
- `working_copy/deliveries_cleaned.csv` → `DEL-0003` (`error_min = 11`, `within_5_min = False`, `row_status = VALID`, `include_in_metrics = True`)
- `working_copy/estimates_cleaned.csv` → `ER-0003` (`include_in_metrics = True`), `ER-0004` (`row_status = VALID`, `include_in_metrics = False`)
- `final/summary_report.md` (Section 5: Timeline for Updated Delivery `DEL-0003`)
- `final/hand_checks/hand_check_02.md`
- Live check command: `.\.venv\Scripts\python.exe working_copy/pipeline.py lookup --delivery-id DEL-0003`

Alternate showcase option B (**notebook example matching official Task 1**): `DEL-0001`
- `raw/deliveries_raw.csv` → `DR-0001` (`order_at = 13:45`, `pickup_at = 14:00`, `arrival_at = 14:25`, `distance_km = 3.20`)
- `raw/estimates_raw.csv` → `ER-0001` (`EST-0001`, `initial`, `20 minutes`)
- `final/hand_checks/hand_check_01.md`
- Live check command: `.\.venv\Scripts\python.exe working_copy/pipeline.py lookup --delivery-id DEL-0001`

## 2. Raw Immutability & Quality-Check Evidence
- `.gitattributes` (`raw/** -text`)
- `raw/checksums.sha256` and `.\.venv\Scripts\python.exe working_copy/pipeline.py verify-raw`
- `final/corrections_log.csv` (`ER-0010` exact re-upload; `DR-0006`/`DR-0007` settled via `raw/followup_report.csv` `FU-001`)
- `final/concerns_register.csv` (`C-01`–`C-17`)
- Conflicting duplicate ID example: `DEL-0020` (`ER-0023`/`ER-0024` both `EST-0020`, `final/hand_checks/hand_check_05.md`)
- Midnight crossing vs. arrival before pickup: `DEL-0004` (`final/hand_checks/hand_check_03.md`) vs. `DEL-0005`
- Non-auto-valid unfinished/cancelled: `DEL-0014` (`unfinished` with `arrival_at`), `DEL-0021` (`cancelled` with `recorded_at < made_at`)
- Unresolved follow-up: `DEL-0012` (`raw/followup_report.csv` `FU-002`)

## 3. One Change Test
Primary showcase option (**surprise result**): **Test (d)** — Busy Market `arrival_at` moved `−5 min`
- `working_copy/predictions_stop2.md` (unedited predictions saved `2026-12-29T16:13:15+05:30`)
- `working_copy/run_change_tests.py`
- `working_copy/change_tests/test_d_busy_market_minus_5min/` (isolated copy + `outputs/metrics_summary.json`)
- `final/change_tests_report.md` (side-by-side comparison + the `8` lost / `7` gained `within ±5 min` trips)
- Alternate quick demo: **Test (b)** (`DEL-0002` `20 minutes → 1200 seconds`) in `working_copy/change_tests/test_b_seconds_1200/` or **Test (e)** (`DEL-0008` `ER-0009` vs `ER-0010` flip after shuffle) in `working_copy/change_tests/test_e_shuffle_rows/`.

## 4. One Limit of the Conclusion
- Primary evidence A (**synthetic data & invented delays**): `raw/original_notes.md`, `facts.md` (Technical Decisions & Limitations), `final/summary_report.md` (Random-Only Subset vs. Expected Offset table, `DEL-0033`–`DEL-0110`).
- Primary evidence B (**unresolved records / tail sensitivity**): `final/summary_report.md` (`DEL-0011` with vs. without: `n=88` vs `n=87`, mean `+5.90` vs `+5.28`, SD `9.74` vs `7.84`), `final/hand_checks/hand_check_04.md`, and `DEL-0012` / `DEL-0013` / `DEL-0032` (`final/concerns_register.csv` `C-08`, `C-09`, `C-17`).
- Verification output: `tests/test_routesense.py` and `working_copy/analysis.ipynb`.
