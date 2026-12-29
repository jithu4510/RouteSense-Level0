#!/usr/bin/env python3
"""Run Stop 2 change tests (a)-(e) on separate isolated copies of raw/ data.

Never modifies raw/ or working_copy/predictions_stop2.md.
"""

from __future__ import annotations

import json
import random
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "working_copy"))

import pipeline  # noqa: E402


def _copy_raw_to(dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for fname in pipeline.RAW_DATA_FILES:
        shutil.copy2(ROOT / "raw" / fname, dest / fname)


def _compact(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "raw_delivery_rows": summary["raw_delivery_rows"],
        "raw_estimate_rows": summary["raw_estimate_rows"],
        "primary": summary["primary_metrics_with_long_trip"],
        "sensitivity_no_long": summary["sensitivity_metrics_without_long_trip"],
        "College Area": summary["by_area"]["College Area"],
        "Busy Market": summary["by_area"]["Busy Market"],
        "Peak": summary["by_peak"]["Peak"],
        "Off-peak": summary["by_peak"]["Off-peak"],
        "delivery_case_groups": summary["delivery_case_groups"],
        "estimate_case_groups": summary["estimate_case_groups"],
    }


def _run_copy(copy_dir: Path) -> dict[str, Any]:
    d_rows = pipeline.read_csv_rows(copy_dir / "deliveries_raw.csv")
    e_rows = pipeline.read_csv_rows(copy_dir / "estimates_raw.csv")
    fu_rows = pipeline.read_csv_rows(copy_dir / "followup_report.csv")
    res = pipeline.clean_and_analyze(d_rows, e_rows, fu_rows)
    out = copy_dir / "outputs"
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics_summary.json").write_text(
        json.dumps(res["summary"], indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    del_fields = list(res["deliveries_cleaned"][0].keys())
    est_fields = list(res["estimates_cleaned"][0].keys())
    pipeline.write_csv_lf(out / "deliveries_cleaned.csv", del_fields, res["deliveries_cleaned"])
    pipeline.write_csv_lf(out / "estimates_cleaned.csv", est_fields, res["estimates_cleaned"])
    return res


def main() -> int:
    pred_path = ROOT / "working_copy" / "predictions_stop2.md"
    if not pred_path.exists():
        print("ERROR: working_copy/predictions_stop2.md missing!", file=sys.stderr)
        return 2

    ok, errs = pipeline.verify_checksums(ROOT / "raw")
    if not ok:
        print(f"ERROR: raw checksum check failed before tests: {errs}", file=sys.stderr)
        return 1

    base_res = _run_copy_from_root()
    base_summary = base_res["summary"]
    base_del_status = {r["delivery_id"]: r["row_status"] for r in base_res["deliveries_cleaned"]}
    included_bm_ids = {
        r["delivery_id"]
        for r in base_res["deliveries_cleaned"]
        if r["include_in_metrics"] == "True" and r["area"] == "Busy Market"
    }
    assert len(included_bm_ids) == 49, f"Expected 49 included Busy Market trips, got {len(included_bm_ids)}"

    ct_root = ROOT / "working_copy" / "change_tests"
    results: dict[str, Any] = {
        "baseline": _compact(base_summary),
        "tests": {},
    }

    # --- Test (a): DEL-0001 estimate 20 -> 15 min, arrival fixed ---
    dir_a = ct_root / "test_a_estimate_20_to_15"
    _copy_raw_to(dir_a)
    e_a = pipeline.read_csv_rows(dir_a / "estimates_raw.csv")
    for r in e_a:
        if r["delivery_id"] == "DEL-0001" and r["estimate_id"] == "EST-0001":
            r["estimate_value"] = "15"
    pipeline.write_csv_lf(dir_a / "estimates_raw.csv", pipeline.ESTIMATES_FIELDS, e_a)
    res_a = _run_copy(dir_a)
    d1_a = next(r for r in res_a["deliveries_cleaned"] if r["delivery_id"] == "DEL-0001")
    results["tests"]["a"] = {
        "description": "DEL-0001 (EST-0001): estimate_value 20 -> 15 min, arrival fixed at 2026-12-08T14:25:00",
        "DEL-0001": {
            "quoted_first_estimate_min": d1_a["quoted_first_estimate_min"],
            "actual_duration_min": d1_a["actual_duration_min"],
            "error_min": d1_a["error_min"],
            "within_5_min": d1_a["within_5_min"],
        },
        "after": _compact(res_a["summary"]),
    }

    # --- Test (b): DEL-0002 20 minutes -> 1200 seconds ---
    dir_b = ct_root / "test_b_seconds_1200"
    _copy_raw_to(dir_b)
    e_b = pipeline.read_csv_rows(dir_b / "estimates_raw.csv")
    for r in e_b:
        if r["delivery_id"] == "DEL-0002" and r["estimate_id"] == "EST-0002":
            r["estimate_value"] = "1200"
            r["estimate_unit"] = "seconds"
    pipeline.write_csv_lf(dir_b / "estimates_raw.csv", pipeline.ESTIMATES_FIELDS, e_b)
    res_b = _run_copy(dir_b)
    d2_b = next(r for r in res_b["deliveries_cleaned"] if r["delivery_id"] == "DEL-0002")
    results["tests"]["b"] = {
        "description": "DEL-0002 (EST-0002): 20 minutes -> 1200 seconds",
        "DEL-0002": {
            "quoted_first_estimate_min": d2_b["quoted_first_estimate_min"],
            "actual_duration_min": d2_b["actual_duration_min"],
            "error_min": d2_b["error_min"],
            "within_5_min": d2_b["within_5_min"],
        },
        "metrics_identical_to_baseline": res_b["summary"]["primary_metrics_with_long_trip"] == base_summary["primary_metrics_with_long_trip"],
        "unit_correction_logged": [c for c in res_b["corrections"] if c["delivery_id"] == "DEL-0002"],
        "after": _compact(res_b["summary"]),
    }

    # --- Test (c): Exact copy of DEL-0009 row ER-0011 with new raw_row_id ER-0115 ---
    dir_c = ct_root / "test_c_exact_message_copy"
    _copy_raw_to(dir_c)
    e_c = pipeline.read_csv_rows(dir_c / "estimates_raw.csv")
    orig_er11 = next(r for r in e_c if r["raw_row_id"] == "ER-0011")
    dup_er115 = dict(orig_er11)
    dup_er115["raw_row_id"] = "ER-0115"
    e_c.append(dup_er115)
    pipeline.write_csv_lf(dir_c / "estimates_raw.csv", pipeline.ESTIMATES_FIELDS, e_c)
    res_c = _run_copy(dir_c)
    er115 = next(r for r in res_c["estimates_cleaned"] if r["raw_row_id"] == "ER-0115")
    er11 = next(r for r in res_c["estimates_cleaned"] if r["raw_row_id"] == "ER-0011")
    results["tests"]["c"] = {
        "description": "Exact copy of ER-0011 (DEL-0009/EST-0009) appended as ER-0115",
        "ER-0011": {"row_status": er11["row_status"], "include_in_metrics": er11["include_in_metrics"]},
        "ER-0115": {
            "row_status": er115["row_status"],
            "include_in_metrics": er115["include_in_metrics"],
            "status_reason": er115["status_reason"],
        },
        "metrics_identical_to_baseline": res_c["summary"]["primary_metrics_with_long_trip"] == base_summary["primary_metrics_with_long_trip"],
        "after": _compact(res_c["summary"]),
    }

    # --- Test (d): Shift arrival_at 5 min earlier for all 49 included Busy Market trips ---
    dir_d = ct_root / "test_d_busy_market_minus_5min"
    _copy_raw_to(dir_d)
    d_d = pipeline.read_csv_rows(dir_d / "deliveries_raw.csv")
    shifted_ids = []
    for r in d_d:
        if r["delivery_id"] in included_bm_ids:
            arr_dt = pipeline.parse_iso(r["arrival_at"])
            assert arr_dt is not None
            r["arrival_at"] = pipeline.fmt_iso(arr_dt - timedelta(minutes=5))
            shifted_ids.append(r["delivery_id"])
    pipeline.write_csv_lf(dir_d / "deliveries_raw.csv", pipeline.DELIVERIES_FIELDS, d_d)
    res_d = _run_copy(dir_d)
    newly_excluded = [
        {
            "delivery_id": r["delivery_id"],
            "row_status": r["row_status"],
            "status_reason": r["status_reason"],
        }
        for r in res_d["deliveries_cleaned"]
        if r["delivery_id"] in included_bm_ids and r["include_in_metrics"] != "True"
    ]
    results["tests"]["d"] = {
        "description": "arrival_at moved 5 minutes earlier for all 49 included Busy Market deliveries",
        "shifted_count": len(shifted_ids),
        "newly_excluded": newly_excluded,
        "after": _compact(res_d["summary"]),
    }

    # --- Test (e): Shuffle row order in BOTH raw CSV copies (keep headers), seed 999 ---
    dir_e = ct_root / "test_e_shuffle_rows"
    _copy_raw_to(dir_e)
    rng = random.Random(999)
    d_e = pipeline.read_csv_rows(dir_e / "deliveries_raw.csv")
    e_e = pipeline.read_csv_rows(dir_e / "estimates_raw.csv")
    rng.shuffle(d_e)
    rng.shuffle(e_e)
    pipeline.write_csv_lf(dir_e / "deliveries_raw.csv", pipeline.DELIVERIES_FIELDS, d_e)
    pipeline.write_csv_lf(dir_e / "estimates_raw.csv", pipeline.ESTIMATES_FIELDS, e_e)
    res_e = _run_copy(dir_e)
    e_del_status = {r["delivery_id"]: r["row_status"] for r in res_e["deliveries_cleaned"]}
    del8_ests = [
        {
            "raw_row_id": x["raw_row_id"],
            "row_status": x["row_status"],
            "include_in_metrics": x["include_in_metrics"],
            "status_reason": x["status_reason"],
        }
        for x in res_e["estimates_cleaned"]
        if x["delivery_id"] == "DEL-0008"
    ]
    base_del8_ests = [
        {
            "raw_row_id": x["raw_row_id"],
            "row_status": x["row_status"],
            "include_in_metrics": x["include_in_metrics"],
        }
        for x in base_res["estimates_cleaned"]
        if x["delivery_id"] == "DEL-0008"
    ]
    results["tests"]["e"] = {
        "description": "Row order shuffled in both raw CSV copies (headers preserved; shuffle seed 999)",
        "metrics_identical_to_baseline": res_e["summary"]["primary_metrics_with_long_trip"] == base_summary["primary_metrics_with_long_trip"],
        "by_area_identical": res_e["summary"]["by_area"] == base_summary["by_area"],
        "by_peak_identical": res_e["summary"]["by_peak"] == base_summary["by_peak"],
        "delivery_statuses_identical": e_del_status == base_del_status,
        "DEL-0008_baseline": base_del8_ests,
        "DEL-0008_after_shuffle": del8_ests,
        "after": _compact(res_e["summary"]),
    }

    (ct_root / "change_test_results.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    ok_post, errs_post = pipeline.verify_checksums(ROOT / "raw")
    if not ok_post:
        print(f"ERROR: raw checksum check failed AFTER tests: {errs_post}", file=sys.stderr)
        return 1

    print("All 5 change tests completed on isolated copies. Raw checksums verified untouched.")
    print(json.dumps(results, indent=2))
    return 0


def _run_copy_from_root() -> dict[str, Any]:
    return pipeline.clean_and_analyze(
        pipeline.read_csv_rows(ROOT / "raw" / "deliveries_raw.csv"),
        pipeline.read_csv_rows(ROOT / "raw" / "estimates_raw.csv"),
        pipeline.read_csv_rows(ROOT / "raw" / "followup_report.csv"),
    )


if __name__ == "__main__":
    raise SystemExit(main())
