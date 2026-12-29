# Hand-Check Worksheet 05 — Conflicting Duplicate estimate_id (`DEL-0020`)

Step-by-step manual verification against `raw/deliveries_raw.csv`, `raw/estimates_raw.csv`, and pipeline output.

- **Raw IDs:** `DR-0020` linked to **two** rows sharing `EST-0020`: `ER-0023` (`14 minutes`) and `ER-0024` (`19 minutes`)
- **Rule check:** Same `estimate_id` with differing fields (`estimate_value`, `recorded_at`, `raw_note`) → NOT an exact re-upload! Mark **ALL** rows involved (including the first) as `UNCERTAIN` and exclude from metrics.
- **Row 1 code output (`ER-0023`):** `row_status=UNCERTAIN`, `include_in_metrics=False`
- **Row 2 code output (`ER-0024`):** `row_status=UNCERTAIN`, `include_in_metrics=False`
- **Delivery code output (`DR-0020`):** `row_status=UNCERTAIN`, `include_in_metrics=False`, `error_min=''`
- **Match?** YES
