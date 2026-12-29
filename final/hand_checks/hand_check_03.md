# Hand-Check Worksheet 03 — Correct Midnight Crossing (`DEL-0004`)

Step-by-step manual verification against `raw/deliveries_raw.csv`, `raw/estimates_raw.csv`, and pipeline output.

- **Raw IDs:** `DR-0004` / `ER-0005` (`EST-0004`)
- **Pickup:** `2026-12-10T23:50:00` (Dec 10, 23:50; off-peak)
- **Arrival:** `2026-12-11T00:10:00` (Dec 11, 00:10 — clock time alone looks earlier than 23:50, full date proves +20 min!)
- **Formula check:** `(3.20 / 12) × 60 + 4 + 0 = 20.0 min` → quoted `20 min`
- **Manual actual duration:** 10 min before midnight + 10 min after midnight = `20 min`
- **Manual error:** `20 - 20 = 0 min` (`within_5_min=True`)
- **Code output:** `actual=20`, `error=0`, `within_5_min=True`, `row_status=VALID`, `include_in_metrics=True`
- **Status reason:** Valid midnight crossing verified using full date-times
- **Match?** YES
