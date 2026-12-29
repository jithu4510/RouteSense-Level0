# Prompts and Approval Log — RouteSense Level 0

This file records the user's prompts, design revisions, approvals, and key decisions for RouteSense Level 0.

## 1. Initial Request (Stop 1 Trigger)
- **Date**: 2026-12-29 (IST)
- **Summary**: Requested a Level 0 foundation and dataset preparation workflow for Asha's delivery service (RouteSense), strictly without ML models, automation, or an app. Asked for a plain-English schema, estimation rule, classification rules, and file plan before writing any code (Stop 1). Official L0 Tasks 1–7 override any conflicting prompt instruction.

## 2. Stop 1 Review — Requested Revisions (Not Approved Yet)
- **Date**: 2026-12-29 (IST)
- **Required changes**:
  1. Split delivery facts and ETA messages into `deliveries_raw.csv` and `estimates_raw.csv`, linked by `delivery_id`, so outcomes are not repeated on every message row.
  2. Flag a first ETA made before or well after pickup (`> 5 min`), any ETA made after arrival, and `recorded_at < made_at`.
  3. Conflicting values under the same ID are `UNCERTAIN`; exact re-upload must match on every field except `raw_row_id`.
  4. Do not auto-mark `unfinished` or `cancelled` rows `VALID`; check timestamps and estimates first, including an unfinished trip that has an `arrival_at`.
  5. Show every delay type, probability, and minute range; allow early and late arrivals; do not tune values to force a conclusion.
  6. Calculate error from the quoted whole-minute ETA.
  7. Keep the very long trip in primary metrics unless evidence shows a recording error; report metrics with and without it.
  8. Add `.gitattributes` with `raw/** -text` so line-ending conversion cannot break checksums after cloning.

## 3. Stop 1 Approval with Conditions
- **Date**: 2026-12-29 (IST)
- **Approval conditions**:
  1. State the exact formula for actual duration, including the baseline the delay offsets are added to.
  2. In `facts.md` and `guide.md`, show the expected average offset built into each area and peak/off-peak group; state that results show whether the method recovers invented delays, not how reliable a real service is.
  3. If a delivery has more than one `"initial"` ETA with different `estimate_id`, mark those rows `UNCERTAIN`. For conflicting duplicate IDs, mark **every** row involved, including the first.
- **Next gate**: Build everything up to **Stop 2** (before any change tests) and report any failed checks.

## 4. Stop 2 — Predictions & Change Tests (Completed)
- **Date**: 2026-12-29T16:13:15+05:30 (IST)
- **Predictions saved unedited**: `working_copy/predictions_stop2.md` (drafted by Claude, reviewed by user; never edited afterwards).
- **Results**: `working_copy/change_tests/change_test_results.json` and `final/change_tests_report.md`.
- **Key surprise**: In Test (d), predicted `within ±5 min` *"likely up"*; actual went **down** (`55/88 = 62.50%` → `54/88 = 61.36%`; Busy Market `24/49 → 23/49`; Peak `28/47 → 24/47`) because `8` early trips (`-4` to `-1`) moved past `-5` while `7` late trips (`+6` to `+10`) moved into `[-5, +5]`.
