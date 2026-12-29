# Hand-Check Worksheet 02 — Mid-Trip ETA Update (`DEL-0003`)

Step-by-step manual verification against `raw/deliveries_raw.csv`, `raw/estimates_raw.csv`, and pipeline output.

- **Raw IDs:** `DR-0003` linked to **two** estimate rows: `ER-0003` (`EST-0003A`, `initial`) and `ER-0004` (`EST-0003B`, `update`)
- **Pickup:** `2026-12-10T17:15:00` (17:15 is **peak** under `[17:00, 20:00)` → `+6 min`)
- **Formula check:** `(4.00 / 20) × 60 + 4 + 6 = 12.0 + 4 + 6 = 22.0 min` → quoted `22 min`
- **First ETA (`EST-0003A`):** `22 minutes`, made `2026-12-10T17:15:00`, recorded `2026-12-10T17:16:00` (`include_in_metrics=True`)
- **Mid-trip update (`EST-0003B`):** `31 minutes`, made `2026-12-10T17:27:00`, recorded `2026-12-10T17:28:00` (`include_in_metrics=False`)
- **Arrival:** `2026-12-10T17:48:00` → manual actual `17:48 - 17:15 = 33 min`
- **Manual error (first ETA ONLY):** `33 - 22 = +11 min` (NOT `33 - 31 = +2 min`); `|11| > 5` → `within_5_min=False`
- **Code output:** `actual=33`, `error=11`, `within_5_min=False`, `row_status=VALID`, `include_in_metrics=True`
- **Match?** YES
