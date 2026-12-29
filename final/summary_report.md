# RouteSense Level 0 — Summary Report (Synthetic Data, Seed 42)

> **Scope notice:** All data are **synthetic** (seed `42`). Results show whether our data-preparation and evaluation method recovers the invented delay structure — **not** how reliable a real delivery service is.

## 1. Error Definition
- `error_min = actual_duration_min - quoted_first_estimate_min`
- Positive (`+`): arrived **later** than quoted (too little time allowed).
- Negative (`−`): arrived **earlier** than quoted (too much time allowed).
- Reliability threshold: within **±5 minutes** (`|error_min| <= 5`).
- Standard deviation: sample SD (`ddof=1`).
- Mid-trip ETA updates **never** replace the first estimate.

## 2. Primary vs. Long-Trip Sensitivity

| View | n | Mean Signed Error (min) | MAE (min) | SD (min) | Within ±5 min |
|---|---:|---:|---:|---:|---:|
| Primary (keeps long trip DEL-0011) | 88 | +5.90 | 7.15 | 9.74 | 62.50% (55/88) |
| Sensitivity (without DEL-0011) | 87 | +5.28 | 6.54 | 7.84 | 63.22% (55/87) |

- Long trip **DEL-0011** (Busy Market, scooter, peak=True): quoted `22 min`, actual `82 min`, error `+60 min`.
- **Decision:** Keep in primary metrics because timestamps and IDs are valid and there is no evidence of a recording error. Correcting it without evidence would fabricate data. Both views are shown side by side for transparency.

## 3. Group Comparisons (Primary, incl. DEL-0011)

### By Area
| Area | n | Mean Signed Error (min) | MAE (min) | SD (min) | Within ±5 min |
|---|---:|---:|---:|---:|---:|
| College Area | 39 | +3.41 | 4.90 | 6.86 | 79.49% (31/39) |
| Busy Market | 49 | +7.88 | 8.94 | 11.20 | 48.98% (24/49) |

### Peak vs. Off-Peak
| Period | n | Mean Signed Error (min) | MAE (min) | SD (min) | Within ±5 min |
|---|---:|---:|---:|---:|---:|
| Peak ([12:00,14:00) & [17:00,20:00)) | 47 | +7.04 | 8.06 | 10.97 | 59.57% (28/47) |
| Off-peak | 41 | +4.59 | 6.10 | 8.03 | 65.85% (27/41) |

### By Delivery Method (Supporting Breakdown)
| Method | n | Mean Signed Error (min) | MAE (min) | SD (min) | Within ±5 min |
|---|---:|---:|---:|---:|---:|
| bicycle | 40 | +5.50 | 6.75 | 7.54 | 62.50% (25/40) |
| scooter | 48 | +6.23 | 7.48 | 11.31 | 62.50% (30/48) |

### Random-Only Subset vs. Built-In Expected Offset (DEL-0033..DEL-0110)
| Area | Period | n | Empirical Mean (min) | Expected Offset (min) | MAE (min) | SD (min) |
|---|---|---:|---:|---:|---:|---:|
| College Area | Off-peak | 15 | +2.60 | +1.575 | 4.73 | 5.37 |
| College Area | Peak | 18 | +4.67 | +4.400 | 5.89 | 8.74 |
| Busy Market | Off-peak | 19 | +7.11 | +3.675 | 8.47 | 10.31 |
| Busy Market | Peak | 26 | +6.85 | +6.500 | 7.69 | 7.03 |

## 4. Row Accounting — Separate Categories
- Raw delivery rows: **110** (110 unique `delivery_id`s)
- Raw estimate rows: **114**

### Delivery Rows by `case_group`
| Category | Count | Included in Metrics? |
|---|---:|---|
| `cancelled_valid` | 5 | No |
| `completed_valid` | 88 | Yes |
| `confirmed_error` | 4 | No |
| `unfinished_valid` | 5 | No |
| `unresolved` | 8 | No |

### Estimate Rows by `case_group`
| Category | Count |
|---|---:|
| `conflicting_duplicate_id` | 2 |
| `eta_timing_uncertain` | 3 |
| `exact_reupload` | 1 |
| `initial_valid` | 101 |
| `missing_or_invalid_estimate` | 1 |
| `multiple_initial_etas` | 2 |
| `timestamp_error` | 3 |
| `update_revision` | 1 |

## 5. Timeline for Updated Delivery (`DEL-0003`)

| Timestamp | Event | Source ID | What Asha Knew |
|---|---|---|---|
| `2026-12-10T17:02:00` | Customer places order | `DR-0003` | Order placed; ETA clock has NOT started yet. |
| `2026-12-10T17:15:00` | Rider picks up parcel | `DR-0003` | Journey begins; pickup inputs known (4.0 km, scooter 20 km/h, handover 4 min, peak +6 min -> 22 min). |
| `2026-12-10T17:15:00` | ETA created (initial): 22 minutes | `ER-0003/EST-0003A` | First estimate sent to customer (governs L0 accuracy check). |
| `2026-12-10T17:16:00` | ETA logged in system (initial) | `ER-0003/EST-0003A` | Message entered dispatch records (22 minutes). |
| `2026-12-10T17:27:00` | ETA created (update): 31 minutes | `ER-0004/EST-0003B` | Revised estimate created mid-trip after congestion; kept for audit only. |
| `2026-12-10T17:28:00` | ETA logged in system (update) | `ER-0004/EST-0003B` | Message entered dispatch records (31 minutes). |
| `2026-12-10T17:48:00` | Parcel delivered (arrival) | `DR-0003` | Actual duration = 33 min. Error vs first ETA (22 min) = +11 min; update (31 min) never replaces first ETA. |

## 6. Excluded Deliveries (IDs & Reasons)

| delivery_id | raw_row_id | delivery_status | row_status | case_group | Reason |
|---|---|---|---|---|---|
| `DEL-0005` | `DR-0005` | `completed` | `CONFIRMED_ERROR` | `confirmed_error` | arrival_at (2026-12-11T15:12:00) earlier than pickup_at (2026-12-11T15:30:00) with full date-times; Linked ETA ER-0006: ETA made_at (2026-12-11T15:30:00) is after arrival_at (2026-12-11T15:12:00) |
| `DEL-0012` | `DR-0012` | `completed` | `UNCERTAIN` | `unresolved` | Missing arrival_at on completed trip; follow-up FU-002 left case unresolved |
| `DEL-0013` | `DR-0013` | `completed` | `UNCERTAIN` | `unresolved` | Linked ETA ER-0015: missing estimate_value or estimate_unit |
| `DEL-0014` | `DR-0014` | `unfinished` | `UNCERTAIN` | `unresolved` | Contradiction: delivery_status is 'unfinished' but arrival_at (2026-12-15T11:41:00) is recorded |
| `DEL-0015` | `DR-0015` | `completed` | `UNCERTAIN` | `unresolved` | Linked ETA ER-0017: First ETA made_at (2026-12-15T15:54:00) before pickup_at (2026-12-15T16:00:00) |
| `DEL-0016` | `DR-0016` | `completed` | `UNCERTAIN` | `unresolved` | Linked ETA ER-0018: First ETA made_at (2026-12-16T12:29:00) well after pickup_at (9 min > 5 min threshold) |
| `DEL-0017` | `DR-0017` | `completed` | `CONFIRMED_ERROR` | `confirmed_error` | Linked ETA ER-0019: ETA made_at (2026-12-16T15:26:00) is after arrival_at (2026-12-16T15:23:00); First ETA made_at (2026-12-16T15:26:00) well after pickup_at (16 min > 5 min threshold) |
| `DEL-0018` | `DR-0018` | `completed` | `CONFIRMED_ERROR` | `confirmed_error` | Linked ETA ER-0020: recorded_at (2026-12-17T09:38:00) earlier than made_at (2026-12-17T09:41:00) |
| `DEL-0019` | `DR-0019` | `completed` | `UNCERTAIN` | `unresolved` | Linked ETA ER-0021: Multiple 'initial' ETAs with different estimate_id (EST-0019A, EST-0019B) for DEL-0019; Linked ETA ER-0022: Multiple 'initial' ETAs with different estimate_id (EST-0019A, EST-0019B) for DEL-0019 |
| `DEL-0020` | `DR-0020` | `completed` | `UNCERTAIN` | `unresolved` | Linked ETA ER-0023: Conflicting duplicate estimate_id EST-0020 (differs on: estimate_value, recorded_at, raw_note); Linked ETA ER-0024: Conflicting duplicate estimate_id EST-0020 (differs on: estimate_value, recorded_at, raw_note) |
| `DEL-0021` | `DR-0021` | `cancelled` | `CONFIRMED_ERROR` | `confirmed_error` | Linked ETA ER-0025: recorded_at (2026-12-18T14:19:00) earlier than made_at (2026-12-18T14:21:00) |
| `DEL-0022` | `DR-0022` | `unfinished` | `VALID` | `unfinished_valid` | Valid in-transit delivery (checks passed; blank arrival_at expected) |
| `DEL-0023` | `DR-0023` | `unfinished` | `VALID` | `unfinished_valid` | Valid in-transit delivery (checks passed; blank arrival_at expected) |
| `DEL-0024` | `DR-0024` | `unfinished` | `VALID` | `unfinished_valid` | Valid in-transit delivery (checks passed; blank arrival_at expected) |
| `DEL-0025` | `DR-0025` | `unfinished` | `VALID` | `unfinished_valid` | Valid in-transit delivery (checks passed; blank arrival_at expected) |
| `DEL-0026` | `DR-0026` | `unfinished` | `VALID` | `unfinished_valid` | Valid in-transit delivery (checks passed; blank arrival_at expected) |
| `DEL-0027` | `DR-0027` | `cancelled` | `VALID` | `cancelled_valid` | Valid cancelled delivery (checks passed; blank arrival_at expected) |
| `DEL-0028` | `DR-0028` | `cancelled` | `VALID` | `cancelled_valid` | Valid cancelled delivery (checks passed; blank arrival_at expected) |
| `DEL-0029` | `DR-0029` | `cancelled` | `VALID` | `cancelled_valid` | Valid cancelled delivery (checks passed; blank arrival_at expected) |
| `DEL-0030` | `DR-0030` | `cancelled` | `VALID` | `cancelled_valid` | Valid cancelled delivery (checks passed; blank arrival_at expected) |
| `DEL-0031` | `DR-0031` | `cancelled` | `VALID` | `cancelled_valid` | Valid cancelled delivery (checks passed; blank arrival_at expected) |
| `DEL-0032` | `DR-0032` | `completed` | `UNCERTAIN` | `unresolved` | Missing or invalid pickup_at timestamp |
