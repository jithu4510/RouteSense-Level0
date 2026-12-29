# Hand-Check Worksheet 01 — Notebook Showcase Trip (`DEL-0001`)

Step-by-step manual verification against `raw/deliveries_raw.csv`, `raw/estimates_raw.csv`, and pipeline output.

- **Raw IDs:** `DR-0001` / `ER-0001` (`EST-0001`)
- **Order time (context only):** `2026-12-08T13:45:00` (NOT used as ETA start)
- **Pickup time (ETA clock start):** `2026-12-08T14:00:00` (14:00 is off-peak under `[12:00, 14:00)`)
- **Inputs:** area = `College Area`, method = `bicycle` (12 km/h), distance = `3.20 km`, handover = `4 min`, peak allowance = `0 min`
- **Formula check:** `(3.20 / 12) × 60 + 4 + 0 = 16.0 + 4 + 0 = 20.0 min` → rounds half-up to `20 min`
- **Quoted ETA:** `20 minutes` (code: `20 min`)
- **Arrival time:** `2026-12-08T14:25:00`
- **Manual actual duration:** `14:25 - 14:00 = 25 min`
- **Manual error:** `25 - 20 = +5 min` (`|error| = 5 <= 5` → within ±5 min = `True`)
- **Code output:** `actual=25`, `error=5`, `within_5_min=True`, `row_status=VALID`, `include_in_metrics=True`
- **Match?** YES
