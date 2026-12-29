# Guide for Asha — RouteSense Level 0

> **Synthetic-data notice:** Every record in this Level 0 dataset is **synthetic** (`random_seed = 42`). These results show whether our cleaning, auditing, and accuracy-measurement method recovers **invented delays** — **not** how reliable a real delivery service is. Real-world advice requires collecting actual dispatch and drop-off records.

## 1. Key Question & Final Answer
**Can customers rely on Asha's first ETA (within ±5 minutes)?**
In this synthetic dataset (`n = 88` valid completed deliveries, keeping the very long trip `DEL-0011`):
- **Mean signed error:** `+5.90 min` (positive means deliveries arrived **later** than quoted — too little time allowed)
- **MAE (average error size):** `7.15 min`
- **Sample SD (`ddof=1`):** `9.74 min`
- **Within ±5 minutes:** `62.50%` (`55 / 88`) — median error is `+4.00 min`, range `−9.00` to `+60.00 min` (`18` early, `5` exact, `65` late).

Using the ±5-minute threshold, **customers could not reliably trust the first ETA in this dataset**, especially in **Busy Market** (`48.98%` within ±5 min) and during **peak hours** (`59.57%` within ±5 min). All 5 Stop 2 change tests are complete (see [final/change_tests_report.md](final/change_tests_report.md)); because the data are synthetic, these findings validate our method rather than real-world service reliability.

## 2. Assumptions & Exact Data-Generation Formulas
### Pickup-Time First ETA Rule (Quoted to Customer)
- Clock starts at `pickup_at`, **never** `order_at`.
- `formula_estimate_min_raw = (distance_km / assumed_speed_kmh) * 60 + handover_min + peak_allowance_min`
  - Bicycle: `12 km/h` · Scooter: `20 km/h` · Handover: `4 min`
  - Peak hours: `[12:00, 14:00)` and `[17:00, 20:00)` based on `pickup_at` → `+6 min` (off-peak `+0 min`)
- Customer-quoted ETA (`estimate_value`): rounded **half-up** to the nearest whole minute.
- **Error formula:** `error_min = actual_duration_min - quoted_first_estimate_min` (uses the customer-quoted value converted to minutes, never the raw unrounded formula).
- **“Well after” pickup definition:** `made_at > pickup_at + 5 min`.

### Exact Actual Duration Formula (Synthetic, Fixed Seed `42`, Untuned)
For the 78 randomly generated completed trips (`DEL-0033`–`DEL-0110`):
```text
baseline_actual_min = (distance_km / assumed_speed_kmh) * 60 + handover_min + peak_allowance_min
                    = formula_estimate_min_raw
total_offset_min    = sum of drawn delay/offset terms below
raw_actual_min      = baseline_actual_min + total_offset_min
actual_duration_min = max(2, round_half_up(raw_actual_min))   (0 rows hit the 2-min floor)
arrival_at          = pickup_at + actual_duration_min minutes
```

| Delay / Offset Component | Applies To | Probability | Range (min) | Expected Contribution (min) |
|---|---|---:|---|---:|
| `base_pace` | All completed | 100% | −6 to +6 (Uniform) | 0.000 |
| `early_handoff` | All completed | 25% | −3 to −1 (Uniform) | −0.500 |
| `handover_wait` | All completed | 30% | +2 to +8 (Uniform) | +1.500 |
| `offpeak_bonus` | Off-peak | 30% | −5 to −1 (Uniform) | −0.900 |
| `peak_congestion` | Peak | 35% | +2 to +9 (Uniform) | +1.925 |
| `busy_market_friction` | Busy Market | 45% | +2 to +10 (Uniform) | +2.700 |
| `college_area_friction` | College Area | 20% | +1 to +5 (Uniform) | +0.600 |
| `rare_disruption` | All completed | 5% | +10 to +25 (Uniform) | +0.875 |

### Expected Average Offset Built Into Each Group vs. Random-Only Empirical Mean
*(These numbers prove the method recovers invented delays — not real-world reliability.)*

| Area / Period Group | Expected Offset (min) | Random-Only `n` | Random-Only Empirical Mean (min) | Difference (min) |
|---|---:|---:|---:|---:|
| College Area \| Off-peak | `+1.575` | 15 | `+2.60` | `+1.02` |
| College Area \| Peak | `+4.400` | 18 | `+4.67` | `+0.27` |
| Busy Market \| Off-peak | `+3.675` | 19 | `+7.11` | `+3.43` |
| Busy Market \| Peak | `+6.500` | 26 | `+6.85` | `+0.35` |

Weighted marginal expected offsets for the random-only subset (`DEL-0033`–`DEL-0110`, `n = 78`):
- Overall: expected `+4.380 min` vs. empirical `+5.59 min`
- College Area: expected `+3.116 min` vs. empirical `+3.73 min` *(exact random-only check: `(15*2.60 + 18*4.6667)/33 = +3.73 min`)*
- Busy Market: expected `+5.307 min` vs. empirical `+6.96 min` *(`(19*7.1053 + 26*6.8462)/45 = +6.96 min`)*
- Peak: expected `+5.641 min` vs. empirical `+5.95 min` *(`(18*4.6667 + 26*6.8462)/44 = +5.95 min`)*
- Off-peak: expected `+2.749 min` vs. empirical `+5.12 min` *(`(15*2.60 + 19*7.1053)/34 = +5.12 min`)*

Small-sample variance — including one `+40 min` disruption in Busy Market off-peak — accounts for the gap between expected and empirical means.

## 3. Why Area and Peak vs. Off-Peak Comparisons Matter
- **By area (primary, incl. `DEL-0011`):** College Area (`n=39`) has mean `+3.41 min`, MAE `4.90 min`, SD `6.86 min`, **`79.49%`** within ±5 min. Busy Market (`n=49`) has mean `+7.88 min`, MAE `8.94 min`, SD `11.20 min`, **`48.98%`** within ±5 min. One city-wide speed/handover rule hides where errors actually concentrate.
- **Peak vs. off-peak (primary, incl. `DEL-0011`):** Peak (`n=47`) has mean `+7.04 min`, MAE `8.06 min`, SD `10.97 min`, **`59.57%`** within ±5 min. Off-peak (`n=41`) has mean `+4.59 min`, MAE `6.10 min`, SD `8.03 min`, **`65.85%`** within ±5 min. Comparing them checks whether Asha's fixed `+6 min` peak allowance covers real-time congestion (and why simple averages miss tail risk).
- **By delivery method (supporting):** Bicycle (`n=40`): mean `+5.50 min`, MAE `6.75 min`, SD `7.54 min`, `62.50%` within ±5 min. Scooter (`n=48`): mean `+6.23 min`, MAE `7.48 min`, SD `11.31 min`, `62.50%` within ±5 min.

## 4. Row Accounting, Exclusions, and Changes
- **Raw files (untouched, SHA-256 verified):** `110` rows in `deliveries_raw.csv`, `114` rows in `estimates_raw.csv`, `2` entries in `followup_report.csv`.
- **Separate delivery categories:**
  - `completed_valid`: `88` (included in primary metrics)
  - `unfinished_valid`: `5` (`DEL-0022`–`DEL-0026`; passed checks, excluded from accuracy)
  - `cancelled_valid`: `5` (`DEL-0027`–`DEL-0031`; passed checks, excluded from accuracy)
  - `confirmed_error`: `4` (`DEL-0005` arrival before pickup; `DEL-0017` ETA after arrival; `DEL-0018` `recorded_at < made_at`; `DEL-0021` cancelled with `recorded_at < made_at`)
  - `unresolved` (`UNCERTAIN`): `8` (`DEL-0012` missing `arrival_at` unresolved by `FU-002`; `DEL-0013` missing estimate value/unit; `DEL-0014` unfinished with `arrival_at`; `DEL-0015` first ETA before pickup; `DEL-0016` first ETA `>5 min` after pickup; `DEL-0019` two distinct `initial` ETAs; `DEL-0020` conflicting duplicate `estimate_id`; `DEL-0032` missing `pickup_at`).
- **Estimate-only exclusions (`estimates_cleaned.csv`):** `ER-0004` (`EST-0003B`, valid mid-trip update — never replaces first ETA), `ER-0010` (exact re-upload of `ER-0009` / `EST-0008`), plus all rows linked to excluded deliveries.
- **Logged changes (`final/corrections_log.csv`):** `ER-0010` excluded as exact re-upload; `DEL-0006` and `DEL-0007` settled as `VALID` distinct orders using `followup_report.csv` (`FU-001`, receipts `RCP-4418` and `RCP-4419`). Full concern register: `final/concerns_register.csv`.

## 5. Very Long Trip Decision (`DEL-0011`: Keep vs. Set Aside vs. Correct)
`DEL-0011` (Busy Market, scooter, peak) was quoted `22 min`, took `82 min` (`+60 min` error), with a valid rider note reporting a road closure and detour.
- **Keep (chosen for primary):** `n=88`, mean `+5.90 min`, MAE `7.15 min`, SD `9.74 min`, within ±5 min `62.50%`. Justified because timestamps and IDs are valid and there is no evidence of a recording mistake; real extreme delays matter to customers.
- **Set aside (shown as sensitivity):** `n=87`, mean `+5.28 min`, MAE `6.54 min`, SD `7.84 min`, within ±5 min `63.22%`. Useful to show the single trip adds `+0.62 min` to the mean and `+1.90 min` to SD — but hiding it from the primary report understates tail risk.
- **Correct (rejected):** Changing `82 min` without confirming evidence would fabricate data.

## 6. Recommendation for Asha (Updated After Stop 2 Change Tests)
- **Keep doing:**
  - Keep original dispatch logs and notes untouched (protected by checksums).
  - Keep delivery facts and ETA messages in separate tables linked by `delivery_id`, with full ISO date-times and message timestamps (`made_at`, `recorded_at`).
  - Evaluate accuracy only against the **first** quoted ETA at pickup, never mid-trip updates.
- **Change:**
  - Treat `College Area` and `Busy Market` separately when setting expectations rather than using one flat rule; **note from Test (d):** if Busy Market riders systematically logged arrivals 5 min late, a larger *average* buffer there would no longer be supported (`+2.88` vs `+3.41`), yet Busy Market's high spread (`SD = 11.20` vs `6.86`) and low ±5 min hit rate (`46.94%` vs `79.49%`) would still justify separate monitoring and wider confidence ranges.
  - Add timestamp sanity checks at log entry (`recorded_at >= made_at`, `arrival_at >= pickup_at`, unique `estimate_id`, single `initial` ETA per delivery, blank `arrival_at` while `unfinished`/`cancelled`).
  - Prevent exact message re-uploads from being counted twice (note from Test (e): which `raw_row_id` is flagged on identical copies depends on input row order, though metrics and delivery statuses do not).
- **Investigate further:**
  - Resolve the `8` `UNCERTAIN` deliveries using missing shop sheets, SMS logs, or device clock checks (see `final/concerns_register.csv`).
  - Check **how riders record "delivered"** in Busy Market — Test (d) shows systematic timestamp lag can flip which area looks later on average and unexpectedly push early trips past `−5 min`.
  - Replace synthetic records with real logged deliveries before changing customer-facing promises.

Full Stop 2 prediction vs. actual comparison: [final/change_tests_report.md](final/change_tests_report.md).
