# Original Dispatch Notes — RouteSense Level 0 (Synthetic)

**Data origin:** ALL records in `raw/` are **synthetic** and generated with fixed random seed `42`.
**Date window covered:** 2026-12-07 to 2026-12-20 (14 days, local time, ISO `YYYY-MM-DDTHH:MM:SS`).
**Service areas:** `College Area`, `Busy Market`.
**Delivery methods:** `bicycle` (12 km/h assumed), `scooter` (20 km/h assumed).
**Follow-up report timestamp:** 2026-12-21 (`followup_report.csv`).

## Asha's First ETA Rule (Pickup-Time Quote)
- ETA clock starts at `pickup_at`, **not** `order_at`.
- Formula using only information known at pickup:
  `formula_estimate_min_raw = (distance_km / assumed_speed_kmh) * 60 + handover_min + peak_allowance_min`
- Assumptions:
  - Bicycle speed: `12 km/h`
  - Scooter speed: `20 km/h`
  - Handover allowance: `4 min`
  - Peak hours: `[12:00, 14:00)` and `[17:00, 20:00)` based on `pickup_at` → `+6 min` (off-peak `+0 min`)
  - Customer-quoted ETA (`estimate_value`): rounded half-up to nearest whole minute.
  - "Well after" pickup threshold for flagging a late initial quote: `made_at > pickup_at + 5 min`.

## Synthetic Actual Duration Formula (Untuned, Fixed Seed 42)
Applied to the 78 random completed trips (`DEL-0033` to `DEL-0110`):
```
baseline_actual_min = (distance_km / assumed_speed_kmh) * 60 + handover_min + peak_allowance_min
                    = formula_estimate_min_raw
total_offset_min    = sum of drawn delay/offset terms below
raw_actual_min      = baseline_actual_min + total_offset_min
actual_duration_min = max(2, round_half_up(raw_actual_min))
arrival_at          = pickup_at + actual_duration_min minutes
```
Floor hits (`actual_duration_min` clamped to 2 min) in this generation: **0**.

| Delay / Offset Component | Applies To | Probability | Range (min) | Expected Contribution (min) |
|---|---|---|---|---|
| `base_pace` | All completed | 100% | -6 to +6 (Uniform) | 0.000 |
| `early_handoff` | All completed | 25% | -3 to -1 (Uniform) | -0.500 |
| `handover_wait` | All completed | 30% | +2 to +8 (Uniform) | +1.500 |
| `offpeak_bonus` | Off-peak | 30% | -5 to -1 (Uniform) | -0.900 |
| `peak_congestion` | Peak | 35% | +2 to +9 (Uniform) | +1.925 |
| `busy_market_friction` | Busy Market | 45% | +2 to +10 (Uniform) | +2.700 |
| `college_area_friction` | College Area | 20% | +1 to +5 (Uniform) | +0.600 |
| `rare_disruption` | All completed | 5% | +10 to +25 (Uniform) | +0.875 |

Expected average offset built into each group (relative to `formula_estimate_min_raw`):
- College Area, Off-peak: `+1.575 min`
- College Area, Peak: `+4.400 min`
- Busy Market, Off-peak: `+3.675 min`
- Busy Market, Peak: `+6.500 min`

## Dispatch Observations at Export
- `DEL-0001`..`DEL-0032` are explicitly labelled fixed scenarios demonstrating all required edge cases (notebook showcase, second 20-min trip, mid-trip ETA update, valid midnight crossing, arrival before pickup, near-identical pair, exact re-upload, genuine repeat trip, very long trip, missing values, unfinished with arrival, ETA timestamp errors, multiple initial ETAs, conflicting duplicate `estimate_id`, cancelled trip with bad ETA, 5 clean unfinished, 5 clean cancelled).
- These synthetic records are designed to verify data preparation and analysis methods; they do **not** measure the reliability of a real delivery service.
