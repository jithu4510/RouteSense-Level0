Saved at: 2026-12-29T16:13:15+05:30

PREDICTIONS DRAFTED BY CLAUDE, REVIEWED BY ME
Baseline: n=88, mean=+5.90, MAE=7.15, within ±5 = 55/88 (62.50%)

a) DEL-0001: estimate 20 -> 15, actual stays 25.
   Error +5 -> +10. n=88. Mean -> +5.95. MAE -> 7.20.
   Within ±5 -> 54/88 (61.36%). SD up slightly.
   College: mean +3.54, MAE 5.03, within 30/39.
   Off-peak: mean +4.71, MAE 6.22, within 26/41.
   Advice unchanged: one trip has little effect.

b) DEL-0002: 20 minutes -> 1200 seconds.
   Error stays -2. All metrics and advice unchanged, because
   1200 seconds converts to 20 minutes.

c) Copy the DEL-0009 row ER-0011 with a new raw_row_id.
   ETA rows 114 -> 115. The copy is CONFIRMED_ERROR and excluded.
   n and all metrics unchanged.

d) Suppose Busy Market riders logged "delivered" 5 minutes late.
   Move arrival 5 minutes earlier for all 49 included Busy Market trips.
   n=88 if no arrival moves to or before pickup.
   Busy mean +7.88 -> +2.88; SD unchanged.
   Overall mean +5.90 -> +3.11. College unchanged.
   MAE likely down and within ±5 likely up (not calculated).
   Advice changes: Busy Market would no longer run later than College,
   so a larger Busy Market buffer would not be supported.

e) Shuffle the data row order in both raw CSV copies, keeping headers.
   All metrics, statuses by delivery_id and advice unchanged.
   For identical copies, which raw_row_id gets flagged could change.
