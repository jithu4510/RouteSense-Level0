# Hand-Check Worksheet 04 — Very Long Trip (Kept in Primary) (`DEL-0011`)

Step-by-step manual verification against `raw/deliveries_raw.csv`, `raw/estimates_raw.csv`, and pipeline output.

- **Raw IDs:** `DR-0011` / `ER-0013` (`EST-0011`)
- **Pickup:** `2026-12-13T18:05:00` (18:05 is **peak** → `+6 min`)
- **Formula check:** `(4.00 / 20) × 60 + 4 + 6 = 12 + 4 + 6 = 22.0 min` → quoted `22 min`
- **Arrival:** `2026-12-13T19:27:00` → manual actual `19:27 - 18:05 = 82 min`
- **Manual error:** `82 - 22 = +60 min` (`within_5_min=False`)
- **Raw note:** `FIXED_SCENARIO: Very long trip (82 min actual). Main market road blocked; long detour.`
- **Policy:** Valid timestamps and IDs, no evidence of recording error → **kept** in primary metrics (`include_in_metrics=True`, `is_long_trip=True`).
- **Code output:** `actual=82`, `error=60`, `row_status=VALID`, `include_in_metrics=True`
- **Match?** YES
