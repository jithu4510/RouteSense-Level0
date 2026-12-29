# Stop 2 Change-Test Report — Predictions vs. Actual Results

Unedited predictions (timestamped `2026-12-29T16:13:15+05:30`): [predictions_stop2.md](../working_copy/predictions_stop2.md) (never edited after saving).
Isolated copies & raw JSON results: [change_test_results.json](../working_copy/change_tests/change_test_results.json).
`raw/` SHA-256 checksums verified untouched before and after all 5 tests.

## Baseline (Before Every Test)
- Raw rows: `110` deliveries, `114` estimates
- Primary (incl. `DEL-0011`): `n = 88`, mean `+5.90 min` (`+5.8977`), MAE `7.15 min` (`7.1477`), SD `9.74 min` (`9.7368`), within ±5 min `55/88 (62.50%)`
- College Area (`n = 39`): mean `+3.41`, MAE `4.90`, SD `6.86`, within ±5 `31/39 (79.49%)`
- Busy Market (`n = 49`): mean `+7.88`, MAE `8.94`, SD `11.20`, within ±5 `24/49 (48.98%)`
- Peak (`n = 47`): mean `+7.04`, MAE `8.06`, SD `10.97`, within ±5 `28/47 (59.57%)`
- Off-peak (`n = 41`): mean `+4.59`, MAE `6.10`, SD `8.03`, within ±5 `27/41 (65.85%)`

---

## Side-by-Side Comparison

| Test | Prediction Summary | Actual Result | Match / Mismatch & Surprises | Advice Changes? |
|---|---|---|---|---|
| **a)** `DEL-0001` (`EST-0001`): `20 → 15 min`, arrival fixed `14:25` | Error `+5 → +10`, `n=88`, mean `+5.95`, MAE `7.20`, within ±5 `54/88 (61.36%)`, SD up slightly; College mean `+3.54`, MAE `5.03`, within `30/39`; Off-peak mean `+4.71`, MAE `6.22`, within `26/41`; advice unchanged. | Error `+5 → +10`, `n=88`, mean **`+5.9545` (`+5.95`)**, MAE **`7.2045` (`7.20`)**, within ±5 **`54/88 (61.36%)`**, SD **`9.7461`** (`+0.0093`); College mean **`+3.5385` (`+3.54`)**, MAE **`5.0256` (`5.03`)**, within **`30/39 (76.92%)`**; Off-peak mean **`+4.7073` (`+4.71`)**, MAE **`6.2195` (`6.22`)**, within **`26/41 (63.41%)`**. | **Exact match.** No surprises. | **No** (single trip moves overall mean by only `+0.06 min`). |
| **b)** `DEL-0002` (`EST-0002`): `20 minutes → 1200 seconds` | Error stays `-2`; all metrics and advice unchanged. | Error **`-2`**, `n=88`, **all primary and group metrics identical** to baseline (`metrics_identical_to_baseline: true`). Conversion logged in `corrections_log` (`ER-0002`: `1200 seconds → 20 minutes`, `UNIT_STANDARDIZATION`). | **Exact match.** No surprises. | **No.** |
| **c)** Exact copy of `ER-0011` (`DEL-0009`/`EST-0009`) added as `ER-0115` | ETA rows `114 → 115`; copy is `CONFIRMED_ERROR` and excluded; `n` and all metrics unchanged. | ETA rows **`114 → 115`**; `ER-0115` = **`CONFIRMED_ERROR`**, `include_in_metrics=False` (`Exact re-upload of ER-0011`); `ER-0011` stays `VALID` & included; `exact_reupload` count `1 → 2`; **all metrics identical** (`metrics_identical_to_baseline: true`). | **Exact match.** No surprises. | **No.** |
| **d)** `arrival_at` moved `−5 min` for all `49` included Busy Market trips | `n=88` if none ≤ pickup; Busy mean `+7.88 → +2.88`, SD unchanged; overall mean `+5.90 → +3.11`; College unchanged; MAE likely down; **within ±5 likely up**; advice changes (no larger Busy Market buffer). | `n=88` (`0` newly excluded); Busy mean **`+2.8776` (`+2.88`)**, Busy SD **`11.2039`** (unchanged); overall mean **`+3.1136` (`+3.11`)**; College unchanged; overall MAE **`7.1477 → 6.0909`** (down), Busy MAE **`8.9388 → 7.0408`** (down). **Within ±5 min:** overall **`55/88 (62.50%) → 54/88 (61.36%)`**, Busy Market **`24/49 (48.98%) → 23/49 (46.94%)`**, Peak **`28/47 (59.57%) → 24/47 (51.06%)`**, Off-peak **`27/41 (65.85%) → 30/41 (73.17%)`**. | **SURPRISE / MISMATCH on `within ±5 min`:** predicted *"likely up"*, actual went **DOWN** overall (`−1` trip), in Busy Market (`−1`), and in Peak (`−4`). Exact cause: **8** slightly-early trips (`-4` to `-1`) moved past `-5` (to `-9` to `-6`), outweighing **7** late trips (`+6` to `+10`) moving into `[-5, +5]`. See trip list below. | **Partial change (nuanced):** A larger *average* Busy Market buffer is **no longer supported** (`+2.88` vs College `+3.41`), **but** separating areas in reporting and reliability goals **still is**, because Busy Market spread (`SD = 11.20` vs `6.86`) and ±5 min hit rate (`46.94%` vs `79.49%`) remain much worse. |
| **e)** Shuffle row order in both raw CSV copies (headers kept, seed `999`) | All metrics, statuses by `delivery_id`, and advice unchanged; which `raw_row_id` gets flagged on identical copies could change. | **All primary, area, and peak metrics identical**; **all `delivery_id` statuses identical**. On `DEL-0008`'s identical pair: baseline kept `ER-0009` (`VALID`) and flagged `ER-0010` (`CONFIRMED_ERROR`); after shuffle, **`ER-0010` stayed `VALID`** and **`ER-0009` was flagged `CONFIRMED_ERROR`** (`Exact re-upload of ER-0010`). | **Exact match.** Row-order swap between `ER-0009` and `ER-0010` happened exactly as predicted! | **No.** |

## Trip-Level Breakdown of Test (d) `within ±5 min` Surprise
- **Lost `within ±5 min` (`8` Busy Market trips — `6` Peak, `2` Off-peak):**
  - `DEL-0002` (Peak): `-2 → -7`
  - `DEL-0041` (Off-peak): `-1 → -6`
  - `DEL-0044` (Peak): `-1 → -6`
  - `DEL-0052` (Peak): `-2 → -7`
  - `DEL-0058` (Peak): `-1 → -6`
  - `DEL-0069` (Peak): `-4 → -9`
  - `DEL-0094` (Peak): `-3 → -8`
  - `DEL-0107` (Off-peak): `-3 → -8`
- **Gained `within ±5 min` (`7` Busy Market trips — `2` Peak, `5` Off-peak):**
  - `DEL-0047` (Off-peak): `+10 → +5`
  - `DEL-0051` (Off-peak): `+9 → +4`
  - `DEL-0066` (Off-peak): `+6 → +1`
  - `DEL-0076` (Off-peak): `+6 → +1`
  - `DEL-0081` (Off-peak): `+6 → +1`
  - `DEL-0096` (Peak): `+7 → +2`
  - `DEL-0101` (Peak): `+10 → +5`
- Net: `−8 + 7 = −1` overall (`55 → 54`), `−6 + 2 = −4` Peak (`28 → 24`), `−2 + 5 = +3` Off-peak (`27 → 30`).
