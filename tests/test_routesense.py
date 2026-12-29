"""Automated verification suite for RouteSense Level 0 (pre- and post-Stop 2 checks)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "working_copy"))

import pipeline  # noqa: E402


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_gitattributes_protects_raw_line_endings():
    content = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "raw/** -text" in content.splitlines()


def test_raw_checksums_pass():
    ok, errs = pipeline.verify_checksums(ROOT / "raw")
    assert ok, f"Checksum failures: {errs}"


def test_raw_generate_refuses_overwrite():
    with pytest.raises(RuntimeError, match="Refusing to overwrite|already contains files"):
        pipeline.generate_raw_dataset(ROOT / "raw", init=False)


def test_split_raw_schema_no_outcomes_in_estimates():
    d_rows = _read_csv(ROOT / "raw" / "deliveries_raw.csv")
    e_rows = _read_csv(ROOT / "raw" / "estimates_raw.csv")
    assert len(d_rows) == 110
    assert len(e_rows) == 114
    est_cols = set(e_rows[0].keys())
    for outcome_col in ("arrival_at", "pickup_at", "order_at", "delivery_status", "distance_km"):
        assert outcome_col not in est_cols
    assert "delivery_id" in d_rows[0] and "delivery_id" in e_rows[0]


def test_row_preservation_and_no_double_counting():
    d_raw = _read_csv(ROOT / "raw" / "deliveries_raw.csv")
    e_raw = _read_csv(ROOT / "raw" / "estimates_raw.csv")
    d_cln = _read_csv(ROOT / "working_copy" / "deliveries_cleaned.csv")
    e_cln = _read_csv(ROOT / "working_copy" / "estimates_cleaned.csv")

    assert len(d_cln) == len(d_raw)
    assert len(e_cln) == len(e_raw)

    d_inc = [r for r in d_cln if r["include_in_metrics"] == "True"]
    e_inc = [r for r in e_cln if r["include_in_metrics"] == "True"]
    assert len(d_inc) == len({r["delivery_id"] for r in d_inc})
    assert len(d_inc) == len(e_inc)
    assert {r["delivery_id"] for r in d_inc} == {r["delivery_id"] for r in e_inc}


def test_edge_cases_classified_correctly():
    d_cln = {r["delivery_id"]: r for r in _read_csv(ROOT / "working_copy" / "deliveries_cleaned.csv")}
    e_by_rid = {r["raw_row_id"]: r for r in _read_csv(ROOT / "working_copy" / "estimates_cleaned.csv")}
    e_by_del: dict[str, list[dict[str, str]]] = {}
    for e in e_by_rid.values():
        e_by_del.setdefault(e["delivery_id"], []).append(e)

    # DEL-0001: notebook showcase (+5 min, within ±5)
    assert d_cln["DEL-0001"]["row_status"] == "VALID"
    assert d_cln["DEL-0001"]["include_in_metrics"] == "True"
    assert float(d_cln["DEL-0001"]["quoted_first_estimate_min"]) == 20.0
    assert float(d_cln["DEL-0001"]["actual_duration_min"]) == 25.0
    assert float(d_cln["DEL-0001"]["error_min"]) == 5.0
    assert d_cln["DEL-0001"]["within_5_min"] == "True"

    # DEL-0002: second clean 20-min trip (-2 min)
    assert d_cln["DEL-0002"]["include_in_metrics"] == "True"
    assert float(d_cln["DEL-0002"]["quoted_first_estimate_min"]) == 20.0
    assert float(d_cln["DEL-0002"]["error_min"]) == -2.0

    # DEL-0003: mid-trip update never replaces first estimate
    assert d_cln["DEL-0003"]["include_in_metrics"] == "True"
    assert float(d_cln["DEL-0003"]["error_min"]) == 11.0
    est3 = {e["estimate_id"]: e for e in e_by_del["DEL-0003"]}
    assert est3["EST-0003A"]["include_in_metrics"] == "True"
    assert est3["EST-0003B"]["row_status"] == "VALID"
    assert est3["EST-0003B"]["include_in_metrics"] == "False"

    # DEL-0004: valid midnight crossing
    assert d_cln["DEL-0004"]["row_status"] == "VALID"
    assert d_cln["DEL-0004"]["include_in_metrics"] == "True"
    assert float(d_cln["DEL-0004"]["actual_duration_min"]) == 20.0
    assert float(d_cln["DEL-0004"]["error_min"]) == 0.0

    # DEL-0005: arrival before pickup
    assert d_cln["DEL-0005"]["row_status"] == "CONFIRMED_ERROR"
    assert d_cln["DEL-0005"]["include_in_metrics"] == "False"

    # DEL-0006 & DEL-0007: near-identical pair settled by FU-001
    for did in ("DEL-0006", "DEL-0007"):
        assert d_cln[did]["row_status"] == "VALID"
        assert d_cln[did]["include_in_metrics"] == "True"

    # DEL-0008: exact re-upload ER-0010 excluded, ER-0009 kept
    assert d_cln["DEL-0008"]["include_in_metrics"] == "True"
    assert e_by_rid["ER-0009"]["row_status"] == "VALID"
    assert e_by_rid["ER-0009"]["include_in_metrics"] == "True"
    assert e_by_rid["ER-0010"]["row_status"] == "CONFIRMED_ERROR"
    assert e_by_rid["ER-0010"]["include_in_metrics"] == "False"

    # DEL-0009 & DEL-0010: genuine repeat trip both kept
    assert d_cln["DEL-0009"]["include_in_metrics"] == "True"
    assert d_cln["DEL-0010"]["include_in_metrics"] == "True"

    # DEL-0011: very long trip kept in primary
    assert d_cln["DEL-0011"]["row_status"] == "VALID"
    assert d_cln["DEL-0011"]["include_in_metrics"] == "True"
    assert d_cln["DEL-0011"]["is_long_trip"] == "True"
    assert float(d_cln["DEL-0011"]["error_min"]) == 60.0

    # Missing values & unresolved follow-up
    assert d_cln["DEL-0012"]["row_status"] == "UNCERTAIN"
    assert d_cln["DEL-0013"]["row_status"] == "UNCERTAIN"
    assert d_cln["DEL-0032"]["row_status"] == "UNCERTAIN"

    # Unfinished with arrival_at -> UNCERTAIN
    assert d_cln["DEL-0014"]["row_status"] == "UNCERTAIN"
    assert d_cln["DEL-0014"]["include_in_metrics"] == "False"

    # ETA timestamp sanity rules
    assert d_cln["DEL-0015"]["row_status"] == "UNCERTAIN"        # before pickup
    assert d_cln["DEL-0016"]["row_status"] == "UNCERTAIN"        # >5 min after pickup
    assert d_cln["DEL-0017"]["row_status"] == "CONFIRMED_ERROR"  # after arrival
    assert d_cln["DEL-0018"]["row_status"] == "CONFIRMED_ERROR"  # recorded < made

    # Multiple 'initial' ETAs with different estimate_id -> ALL UNCERTAIN
    assert d_cln["DEL-0019"]["row_status"] == "UNCERTAIN"
    for e in e_by_del["DEL-0019"]:
        assert e["row_status"] == "UNCERTAIN"
        assert e["include_in_metrics"] == "False"

    # Conflicting duplicate estimate_id -> ALL rows incl. first UNCERTAIN
    assert d_cln["DEL-0020"]["row_status"] == "UNCERTAIN"
    assert len(e_by_del["DEL-0020"]) == 2
    for e in e_by_del["DEL-0020"]:
        assert e["row_status"] == "UNCERTAIN"
        assert e["include_in_metrics"] == "False"

    # Cancelled with bad ETA -> CONFIRMED_ERROR (not auto-VALID)
    assert d_cln["DEL-0021"]["row_status"] == "CONFIRMED_ERROR"
    assert d_cln["DEL-0021"]["include_in_metrics"] == "False"

    # Clean unfinished (5) and cancelled (5)
    for idx in range(22, 27):
        r = d_cln[f"DEL-{idx:04d}"]
        assert r["row_status"] == "VALID" and r["case_group"] == "unfinished_valid" and r["include_in_metrics"] == "False"
    for idx in range(27, 32):
        r = d_cln[f"DEL-{idx:04d}"]
        assert r["row_status"] == "VALID" and r["case_group"] == "cancelled_valid" and r["include_in_metrics"] == "False"


def test_unit_conversion_and_quoted_eta_error_logic():
    """Unit test: seconds->minutes conversion helper and quoted-ETA error rule."""
    # Pure unit check (no Stop 2 dataset mutation precomputed before predictions)
    val, err = pipeline.normalize_unit_to_minutes("1200", "seconds")
    assert err is None and val == 20.0
    val2, err2 = pipeline.normalize_unit_to_minutes("20", "minutes")
    assert err2 is None and val2 == 20.0
    val3, err3 = pipeline.normalize_unit_to_minutes("", "minutes")
    assert val3 is None and err3 is not None

    # Verify error uses quoted ETA rather than formula_estimate_min_raw
    d_raw = _read_csv(ROOT / "raw" / "deliveries_raw.csv")
    e_raw = _read_csv(ROOT / "raw" / "estimates_raw.csv")
    fu = _read_csv(ROOT / "raw" / "followup_report.csv")
    d_mod = [dict(r) for r in d_raw]
    for r in d_mod:
        if r["delivery_id"] == "DEL-0001":
            r["formula_estimate_min_raw"] = "19.6000"  # differs from quoted 20
    res2 = pipeline.clean_and_analyze(d_mod, e_raw, fu)
    d1 = next(r for r in res2["deliveries_cleaned"] if r["delivery_id"] == "DEL-0001")
    assert float(d1["error_min"]) == 5.0  # 25 - 20, NOT 25 - 19.6


def test_delivery_table_exact_reupload_and_conflict_rules():
    """Unit test both duplicate rules on deliveries_raw.csv directly."""
    d_raw = _read_csv(ROOT / "raw" / "deliveries_raw.csv")
    e_raw = _read_csv(ROOT / "raw" / "estimates_raw.csv")
    fu = _read_csv(ROOT / "raw" / "followup_report.csv")

    # Exact re-upload of DEL-0001
    exact = dict(d_raw[0])
    exact["raw_row_id"] = "DR-9991"
    res_exact = pipeline.clean_and_analyze(d_raw + [exact], e_raw, fu)
    by_rid = {r["raw_row_id"]: r for r in res_exact["deliveries_cleaned"]}
    assert by_rid["DR-0001"]["row_status"] == "VALID"
    assert by_rid["DR-9991"]["row_status"] == "CONFIRMED_ERROR"
    assert by_rid["DR-9991"]["include_in_metrics"] == "False"

    # Conflicting duplicate delivery_id for DEL-0001 (BOTH rows incl. first -> UNCERTAIN)
    conflict = dict(d_raw[0])
    conflict["raw_row_id"] = "DR-9992"
    conflict["arrival_at"] = "2026-12-08T14:30:00"
    res_conf = pipeline.clean_and_analyze(d_raw + [conflict], e_raw, fu)
    by_rid_c = {r["raw_row_id"]: r for r in res_conf["deliveries_cleaned"]}
    assert by_rid_c["DR-0001"]["row_status"] == "UNCERTAIN"
    assert by_rid_c["DR-9992"]["row_status"] == "UNCERTAIN"
    assert by_rid_c["DR-0001"]["include_in_metrics"] == "False"
    assert by_rid_c["DR-9992"]["include_in_metrics"] == "False"


def test_metrics_summary_matches_independent_recompute():
    d_cln = _read_csv(ROOT / "working_copy" / "deliveries_cleaned.csv")
    summary = json.loads((ROOT / "final" / "metrics_summary.json").read_text(encoding="utf-8"))
    errs = [float(r["error_min"]) for r in d_cln if r["include_in_metrics"] == "True"]
    p = summary["primary_metrics_with_long_trip"]
    assert p["n"] == len(errs) == 88
    assert abs(p["mean_signed_error_min"] - (sum(errs) / len(errs))) < 1e-3
    assert abs(p["mae_min"] - (sum(abs(e) for e in errs) / len(errs))) < 1e-3
    within_5 = sum(1 for e in errs if abs(e) <= 5.0)
    assert abs(p["pct_within_5_min"] - (100.0 * within_5 / len(errs))) < 0.02

    # Check sensitivity omits exactly DEL-0011
    s = summary["sensitivity_metrics_without_long_trip"]
    assert s["n"] == 87


def test_hand_check_worksheets_exist_and_match():
    hc_dir = ROOT / "final" / "hand_checks"
    files = sorted(hc_dir.glob("hand_check_*.md"))
    assert len(files) == 5
    for f in files:
        txt = f.read_text(encoding="utf-8")
        assert "Match?** YES" in txt


def test_stop2_guard_and_change_test_outputs():
    pred = ROOT / "working_copy" / "predictions_stop2.md"
    assert pred.exists()
    assert pipeline.run_change_tests_guard(ROOT) == 0
    results_path = ROOT / "working_copy" / "change_tests" / "change_test_results.json"
    assert results_path.exists()
    data = json.loads(results_path.read_text(encoding="utf-8"))
    assert data["tests"]["b"]["metrics_identical_to_baseline"] is True
    assert data["tests"]["c"]["metrics_identical_to_baseline"] is True
    assert data["tests"]["c"]["after"]["raw_estimate_rows"] == 115
    assert data["tests"]["c"]["ER-0115"]["row_status"] == "CONFIRMED_ERROR"
    assert data["tests"]["d"]["after"]["primary"]["n"] == 88
    assert data["tests"]["e"]["metrics_identical_to_baseline"] is True
    assert data["tests"]["e"]["delivery_statuses_identical"] is True


def test_markdown_tables_aligned_and_match_metrics_json():
    """Verify every Markdown table in final/ and root docs has consistent column counts."""
    md_files = (
        list((ROOT / "final").rglob("*.md"))
        + [ROOT / "README.md", ROOT / "guide.md", ROOT / "facts.md", ROOT / "video_evidence.md"]
    )
    for md in md_files:
        lines = md.read_text(encoding="utf-8").splitlines()
        in_table = False
        header_cols = None
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if s.startswith("|") and s.endswith("|"):
                ncols = len(s.replace(r"\|", "ESCAPED").split("|")[1:-1])
                if not in_table:
                    in_table = True
                    header_cols = ncols
                else:
                    assert ncols == header_cols, (
                        f"{md.relative_to(ROOT)}:{idx} expected {header_cols} cols, got {ncols}: {s}"
                    )
            else:
                in_table = False
                header_cols = None

    # Specifically verify every column in Random-Only Subset table matches metrics_summary.json
    summary = json.loads((ROOT / "final" / "metrics_summary.json").read_text(encoding="utf-8"))
    report_lines = (ROOT / "final" / "summary_report.md").read_text(encoding="utf-8").splitlines()
    start = next(
        i for i, ln in enumerate(report_lines)
        if ln.startswith("### Random-Only Subset vs. Built-In Expected Offset")
    )
    header = [c.strip() for c in report_lines[start + 1].split("|")[1:-1]]
    assert header == [
        "Area", "Period", "n", "Empirical Mean (min)",
        "Expected Offset (min)", "MAE (min)", "SD (min)",
    ]
    rows = []
    for ln in report_lines[start + 3:]:
        if not ln.strip().startswith("|"):
            break
        rows.append([c.strip() for c in ln.split("|")[1:-1]])
    assert len(rows) == len(summary["random_by_area_peak"])
    for cells in rows:
        area, period, n_s, emp_s, exp_s, mae_s, sd_s = cells
        m = summary["random_by_area_peak"][f"{area} | {period}"]
        assert int(n_s) == m["n"]
        assert emp_s == f"{m['mean_signed_error_min']:+.2f}"
        assert exp_s == f"{m['expected_model_offset_min']:+.3f}"
        assert mae_s == f"{m['mae_min']:.2f}"
        assert sd_s == f"{m['std_signed_error_min']:.2f}"
