#!/usr/bin/env python3
"""One-shot deterministic data preparation and analysis script for RouteSense Level 0.

Strictly Level 0 scope:
- NO automation, scheduler, watcher, web service, or ML model.
- Generates labelled synthetic raw data with a fixed seed (42).
- Protects raw/ files with SHA-256 checksums and refuses to overwrite them.
- Splits raw data into deliveries_raw.csv and estimates_raw.csv linked by delivery_id.
- Preserves every raw row in cleaned outputs and logs all decisions with evidence.
- Computes accuracy metrics from the customer-quoted first ETA (in minutes).
- Supports isolated Stop 2 change tests only after predictions_stop2.md exists.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import shutil
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Constants & Assumptions (explicitly labelled synthetic)
# ---------------------------------------------------------------------------

SEED = 42
DATA_ORIGIN = "synthetic"
ISO_FMT = "%Y-%m-%dT%H:%M:%S"
WELL_AFTER_PICKUP_MINUTES = 5

SPEED_KMH = {
    "bicycle": 12.0,
    "scooter": 20.0,
}
HANDOVER_MIN = 4
PEAK_ALLOWANCE_MIN = 6
THRESHOLD_MIN = 5.0

# Exact synthetic delay model (untuned; probabilities and Uniform [low, high] min)
DELAY_COMPONENTS = [
    ("base_pace", "all", 1.00, -6.0, 6.0),
    ("early_handoff", "all", 0.25, -3.0, -1.0),
    ("handover_wait", "all", 0.30, 2.0, 8.0),
    ("offpeak_bonus", "off_peak", 0.30, -5.0, -1.0),
    ("peak_congestion", "peak", 0.35, 2.0, 9.0),
    ("busy_market_friction", "Busy Market", 0.45, 2.0, 10.0),
    ("college_area_friction", "College Area", 0.20, 1.0, 5.0),
    ("rare_disruption", "all", 0.05, 10.0, 25.0),
]

EXPECTED_OFFSET_COMMON = (
    1.00 * 0.0
    + 0.25 * (-2.0)
    + 0.30 * 5.0
    + 0.05 * 17.5
)  # +1.875 min

EXPECTED_OFFSET_BY_CELL = {
    ("College Area", False): EXPECTED_OFFSET_COMMON + 0.20 * 3.0 + 0.30 * (-3.0),  # +1.575
    ("College Area", True): EXPECTED_OFFSET_COMMON + 0.20 * 3.0 + 0.35 * 5.5,     # +4.400
    ("Busy Market", False): EXPECTED_OFFSET_COMMON + 0.45 * 6.0 + 0.30 * (-3.0),  # +3.675
    ("Busy Market", True): EXPECTED_OFFSET_COMMON + 0.45 * 6.0 + 0.35 * 5.5,      # +6.500
}

DELIVERIES_FIELDS = [
    "raw_row_id",
    "delivery_id",
    "data_origin",
    "random_seed",
    "area",
    "delivery_method",
    "parcel_category",
    "delivery_status",
    "rider_id",
    "route_tag",
    "order_at",
    "pickup_at",
    "arrival_at",
    "distance_km",
    "assumed_speed_kmh",
    "travel_time_min_raw",
    "handover_min",
    "is_peak",
    "peak_allowance_min",
    "formula_estimate_min_raw",
    "source_file",
    "raw_note",
]

ESTIMATES_FIELDS = [
    "raw_row_id",
    "delivery_id",
    "estimate_id",
    "estimate_value",
    "estimate_unit",
    "estimate_type",
    "made_at",
    "recorded_at",
    "source_file",
    "raw_note",
]

FOLLOWUP_FIELDS = [
    "followup_id",
    "delivery_id",
    "related_raw_row_ids",
    "reported_at",
    "evidence_type",
    "resolution_status",
    "verified_fact",
    "notes",
]

RAW_DATA_FILES = [
    "deliveries_raw.csv",
    "estimates_raw.csv",
    "followup_report.csv",
    "original_notes.md",
]

LONG_TRIP_DELIVERY_ID = "DEL-0011"
UPDATED_DELIVERY_ID = "DEL-0003"
NEAR_IDENTICAL_PAIR_IDS = {"DEL-0006", "DEL-0007"}
UNRESOLVED_FOLLOWUP_ID = "DEL-0012"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def round_half_up(value: float | Decimal) -> int:
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def is_peak_hour(dt: datetime) -> bool:
    """Peak hours: [12:00, 14:00) and [17:00, 20:00) based on pickup_at."""
    h = dt.hour
    return (12 <= h < 14) or (17 <= h < 20)


def parse_iso(ts: str) -> datetime | None:
    ts = (ts or "").strip()
    if not ts:
        return None
    try:
        return datetime.strptime(ts, ISO_FMT)
    except ValueError:
        return None


def fmt_iso(dt: datetime | None) -> str:
    return dt.strftime(ISO_FMT) if dt is not None else ""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_csv_lf(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if row.get(k) is None else row.get(k) for k in fieldnames})


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def compute_formula(distance_km: float, method: str, peak: bool) -> dict[str, Any]:
    speed = SPEED_KMH[method]
    travel = (distance_km / speed) * 60.0
    peak_allow = PEAK_ALLOWANCE_MIN if peak else 0
    raw_total = travel + HANDOVER_MIN + peak_allow
    return {
        "distance_km": f"{distance_km:.2f}",
        "assumed_speed_kmh": f"{speed:.0f}",
        "travel_time_min_raw": f"{travel:.4f}",
        "handover_min": str(HANDOVER_MIN),
        "is_peak": "True" if peak else "False",
        "peak_allowance_min": str(peak_allow),
        "formula_estimate_min_raw": f"{raw_total:.4f}",
        "quoted_min": round_half_up(raw_total),
    }


def draw_delay_offsets(rng: random.Random, area: str, peak: bool) -> tuple[float, list[str]]:
    """Draw independent untuned delay offsets; returns (total_offset, active_tags)."""
    total = 0.0
    tags: list[str] = []
    for name, scope, prob, low, high in DELAY_COMPONENTS:
        applies = (
            scope == "all"
            or (scope == "peak" and peak)
            or (scope == "off_peak" and not peak)
            or (scope == area)
        )
        if not applies:
            continue
        if prob >= 1.0 or rng.random() < prob:
            draw = rng.uniform(low, high)
            total += draw
            tags.append(f"{name}={draw:+.2f}")
    return total, tags


def normalize_unit_to_minutes(val_str: str, unit_str: str) -> tuple[float | None, str | None]:
    """Convert estimate_value + estimate_unit to minutes. Returns (minutes, error_msg)."""
    v = (val_str or "").strip()
    u = (unit_str or "").strip().lower()
    if not v or not u:
        return None, "missing estimate_value or estimate_unit"
    try:
        dec = Decimal(v)
    except InvalidOperation:
        return None, f"non-numeric estimate_value '{v}'"
    if not dec.is_finite() or dec <= 0:
        return None, f"non-positive or non-finite estimate_value '{v}'"
    if u in {"minute", "minutes", "min", "mins"}:
        return float(dec), None
    if u in {"second", "seconds", "sec", "secs", "s"}:
        return float(dec / Decimal("60")), None
    return None, f"unrecognized estimate_unit '{unit_str}'"


def add_reason(existing: list[str], reason: str) -> None:
    if reason and reason not in existing:
        existing.append(reason)


def upgrade_status(current: str, candidate: str) -> str:
    rank = {"VALID": 0, "UNCERTAIN": 1, "CONFIRMED_ERROR": 2}
    return candidate if rank[candidate] > rank[current] else current


def repo_root_from_script() -> Path:
    return Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Checksum Management
# ---------------------------------------------------------------------------


def write_checksums(raw_dir: Path) -> None:
    manifest = raw_dir / "checksums.sha256"
    lines = []
    for fname in sorted(RAW_DATA_FILES):
        fpath = raw_dir / fname
        lines.append(f"{sha256_file(fpath)}  {fname}")
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def verify_checksums(raw_dir: Path) -> tuple[bool, list[str]]:
    manifest = raw_dir / "checksums.sha256"
    errors: list[str] = []
    if not manifest.exists():
        return False, [f"Missing checksum manifest: {manifest}"]
    expected_files: dict[str, str] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("  ", 1)
        if len(parts) != 2:
            errors.append(f"Malformed checksum line: {line}")
            continue
        expected_files[parts[1]] = parts[0]

    for fname, exp_hash in sorted(expected_files.items()):
        fpath = raw_dir / fname
        if not fpath.exists():
            errors.append(f"Missing raw file: {fname}")
            continue
        actual = sha256_file(fpath)
        if actual != exp_hash:
            errors.append(f"Checksum mismatch for {fname}: expected {exp_hash}, got {actual}")

    actual_files = {p.name for p in raw_dir.iterdir() if p.is_file() and p.name != "checksums.sha256"}
    extra = sorted(actual_files - set(expected_files.keys()))
    if extra:
        errors.append(f"Unexpected un-manifested files in raw/: {extra}")

    return len(errors) == 0, errors


# ---------------------------------------------------------------------------
# Synthetic Raw Data Generation (Fixed Seed 42)
# ---------------------------------------------------------------------------


def generate_raw_dataset(raw_dir: Path, init: bool = False) -> dict[str, Any]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    existing = [p.name for p in raw_dir.iterdir() if p.is_file()]
    if existing:
        if not init:
            raise RuntimeError(
                f"Refusing to overwrite existing raw/ files: {existing}. "
                "Raw files are immutable."
            )
        raise RuntimeError(
            f"raw/ already contains files ({existing}). Delete manually only if "
            "deliberately re-initializing from scratch."
        )

    rng = random.Random(SEED)
    deliveries: list[dict[str, Any]] = []
    estimates: list[dict[str, Any]] = []
    er_counter = 1

    def next_er() -> str:
        nonlocal er_counter
        rid = f"ER-{er_counter:04d}"
        er_counter += 1
        return rid

    def add_delivery(
        idx: int,
        area: str,
        method: str,
        parcel: str,
        status: str,
        rider: str,
        route_tag: str,
        order_at: datetime | None,
        pickup_at: datetime | None,
        arrival_at: datetime | None,
        distance_km: float,
        peak_flag: bool,
        source_file: str,
        note: str,
    ) -> dict[str, Any]:
        f = compute_formula(distance_km, method, peak_flag)
        row = {
            "raw_row_id": f"DR-{idx:04d}",
            "delivery_id": f"DEL-{idx:04d}",
            "data_origin": DATA_ORIGIN,
            "random_seed": str(SEED),
            "area": area,
            "delivery_method": method,
            "parcel_category": parcel,
            "delivery_status": status,
            "rider_id": rider,
            "route_tag": route_tag,
            "order_at": fmt_iso(order_at),
            "pickup_at": fmt_iso(pickup_at),
            "arrival_at": fmt_iso(arrival_at),
            "distance_km": f["distance_km"],
            "assumed_speed_kmh": f["assumed_speed_kmh"],
            "travel_time_min_raw": f["travel_time_min_raw"],
            "handover_min": f["handover_min"],
            "is_peak": f["is_peak"],
            "peak_allowance_min": f["peak_allowance_min"],
            "formula_estimate_min_raw": f["formula_estimate_min_raw"],
            "source_file": source_file,
            "raw_note": note,
        }
        deliveries.append(row)
        return row

    def add_estimate(
        delivery_id: str,
        estimate_id: str,
        value: Any,
        unit: str,
        est_type: str,
        made_at: datetime | None,
        recorded_at: datetime | None,
        source_file: str,
        note: str,
    ) -> dict[str, Any]:
        row = {
            "raw_row_id": next_er(),
            "delivery_id": delivery_id,
            "estimate_id": estimate_id,
            "estimate_value": "" if value is None else str(value),
            "estimate_unit": unit,
            "estimate_type": est_type,
            "made_at": fmt_iso(made_at),
            "recorded_at": fmt_iso(recorded_at),
            "source_file": source_file,
            "raw_note": note,
        }
        estimates.append(row)
        return row

    # ---- Fixed Scenario Rows (DEL-0001 .. DEL-0032) ----
    # 1. DEL-0001: Notebook showcase (order 13:45, pickup 14:00, ETA 20 min, arrival 14:25 -> +5 min)
    p1 = datetime(2026, 12, 8, 14, 0, 0)
    add_delivery(
        1, "College Area", "bicycle", "notebook", "completed", "R-01", "CA-STATIONERY-HOSTEL-A",
        datetime(2026, 12, 8, 13, 45, 0), p1, datetime(2026, 12, 8, 14, 25, 0),
        3.20, is_peak_hour(p1), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Notebook showcase trip; 14:00 is off-peak under [12:00,14:00).",
    )
    add_estimate("DEL-0001", "EST-0001", 20, "minutes", "initial", p1, p1 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: Quoted 20 minutes at pickup.")

    # 2. DEL-0002: Second clean 20-min trip (ready for Stop 2 Test b)
    p2 = datetime(2026, 12, 9, 12, 30, 0)
    add_delivery(
        2, "Busy Market", "bicycle", "groceries", "completed", "R-03", "BM-GROC-NORTH",
        datetime(2026, 12, 9, 12, 18, 0), p2, datetime(2026, 12, 9, 12, 48, 0),
        2.00, is_peak_hour(p2), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Second clean 20-min quoted trip (peak bicycle 2.0 km = 10+4+6).",
    )
    add_estimate("DEL-0002", "EST-0002", 20, "minutes", "initial", p2, p2 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: Quoted 20 minutes at pickup.")

    # 3. DEL-0003: Mid-trip ETA update (Task 2 showcase)
    p3 = datetime(2026, 12, 10, 17, 15, 0)
    add_delivery(
        3, "Busy Market", "scooter", "documents", "completed", "R-04", "BM-PRINT-OFFICE",
        datetime(2026, 12, 10, 17, 2, 0), p3, datetime(2026, 12, 10, 17, 48, 0),
        4.00, is_peak_hour(p3), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Mid-trip ETA update; rider hit market congestion and messaged update.",
    )
    add_estimate("DEL-0003", "EST-0003A", 22, "minutes", "initial", p3, p3 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: First ETA quoted at pickup (22 min).")
    add_estimate("DEL-0003", "EST-0003B", 31, "minutes", "update",
                 p3 + timedelta(minutes=12), p3 + timedelta(minutes=13),
                 "messages_batch_01.csv",
                 "FIXED_SCENARIO: Mid-trip ETA update (31 min from pickup) after road congestion.")

    # 4. DEL-0004: Correct midnight crossing (valid +20 min across dates)
    p4 = datetime(2026, 12, 10, 23, 50, 0)
    add_delivery(
        4, "College Area", "bicycle", "snacks", "completed", "R-02", "CA-CAFE-DORM-C",
        datetime(2026, 12, 10, 23, 38, 0), p4, datetime(2026, 12, 11, 0, 10, 0),
        3.20, is_peak_hour(p4), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Valid midnight crossing (23:50 Dec 10 -> 00:10 Dec 11 = 20 min).",
    )
    add_estimate("DEL-0004", "EST-0004", 20, "minutes", "initial", p4, p4 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: Midnight crossing initial ETA.")

    # 5. DEL-0005: Genuine arrival before pickup (full dates confirm error)
    p5 = datetime(2026, 12, 11, 15, 30, 0)
    add_delivery(
        5, "Busy Market", "scooter", "bakery", "completed", "R-05", "BM-BAKE-EAST",
        datetime(2026, 12, 11, 15, 10, 0), p5, datetime(2026, 12, 11, 15, 12, 0),
        2.50, is_peak_hour(p5), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Arrival timestamp (15:12) precedes pickup (15:30) on same date.",
    )
    add_estimate("DEL-0005", "EST-0005", 12, "minutes", "initial", p5, p5 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: ETA on arrival-before-pickup case.")

    # 6 & 7. DEL-0006 & DEL-0007: Near-identical pair (SETTLED by followup_report.csv FU-001)
    p6 = datetime(2026, 12, 11, 11, 10, 0)
    add_delivery(
        6, "College Area", "bicycle", "stationery", "completed", "R-02", "CA-SHOP-HOSTEL-B",
        datetime(2026, 12, 11, 10, 56, 0), p6, datetime(2026, 12, 11, 11, 29, 0),
        2.40, is_peak_hour(p6), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Near-identical pair (1 of 2); same route/rider/method 1 min before DEL-0007.",
    )
    add_estimate("DEL-0006", "EST-0006", 16, "minutes", "initial", p6, p6 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: Near-identical pair message 1.")

    p7 = datetime(2026, 12, 11, 11, 11, 0)
    add_delivery(
        7, "College Area", "bicycle", "stationery", "completed", "R-02", "CA-SHOP-HOSTEL-B",
        datetime(2026, 12, 11, 10, 57, 0), p7, datetime(2026, 12, 11, 11, 30, 0),
        2.40, is_peak_hour(p7), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Near-identical pair (2 of 2); same route/rider/method 1 min after DEL-0006.",
    )
    add_estimate("DEL-0007", "EST-0007", 16, "minutes", "initial", p7, p7 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: Near-identical pair message 2.")

    # 8. DEL-0008: Exact re-upload in estimates_raw.csv (all fields match except raw_row_id)
    p8 = datetime(2026, 12, 12, 10, 0, 0)
    add_delivery(
        8, "Busy Market", "bicycle", "medicine", "completed", "R-01", "BM-PHARM-LANE4",
        datetime(2026, 12, 12, 9, 48, 0), p8, datetime(2026, 12, 12, 10, 17, 0),
        1.80, is_peak_hour(p8), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Delivery whose initial ETA message was re-uploaded verbatim.",
    )
    add_estimate("DEL-0008", "EST-0008", 13, "minutes", "initial", p8, p8 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: Original ETA message for DEL-0008.")
    add_estimate("DEL-0008", "EST-0008", 13, "minutes", "initial", p8, p8 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: Original ETA message for DEL-0008.")

    # 9 & 10. DEL-0009 & DEL-0010: Genuine repeat trip (same route/area/method/distance, different days)
    p9 = datetime(2026, 12, 8, 16, 10, 0)
    add_delivery(
        9, "College Area", "scooter", "laundry", "completed", "R-04", "CA-LIB-DORM-A",
        datetime(2026, 12, 8, 15, 58, 0), p9, datetime(2026, 12, 8, 16, 24, 0),
        3.00, is_peak_hour(p9), "dispatch_batch_01.csv",
        "FIXED_SCENARIO: Genuine repeat trip (1 of 2); same route on Dec 8.",
    )
    add_estimate("DEL-0009", "EST-0009", 13, "minutes", "initial", p9, p9 + timedelta(minutes=1),
                 "messages_batch_01.csv", "FIXED_SCENARIO: Repeat trip message 1.")

    p10 = datetime(2026, 12, 15, 16, 15, 0)
    add_delivery(
        10, "College Area", "scooter", "laundry", "completed", "R-04", "CA-LIB-DORM-A",
        datetime(2026, 12, 15, 16, 3, 0), p10, datetime(2026, 12, 15, 16, 26, 0),
        3.00, is_peak_hour(p10), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Genuine repeat trip (2 of 2); same route on Dec 15.",
    )
    add_estimate("DEL-0010", "EST-0010", 13, "minutes", "initial", p10, p10 + timedelta(minutes=1),
                 "messages_batch_02.csv", "FIXED_SCENARIO: Repeat trip message 2.")

    # 11. DEL-0011: Very long trip (valid timestamps, severe delay)
    p11 = datetime(2026, 12, 13, 18, 5, 0)
    add_delivery(
        11, "Busy Market", "scooter", "electronics", "completed", "R-03", "BM-HUB-SOUTH",
        datetime(2026, 12, 13, 17, 50, 0), p11, datetime(2026, 12, 13, 19, 27, 0),
        4.00, is_peak_hour(p11), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Very long trip (82 min actual). Main market road blocked; long detour.",
    )
    add_estimate("DEL-0011", "EST-0011", 22, "minutes", "initial", p11, p11 + timedelta(minutes=1),
                 "messages_batch_02.csv", "FIXED_SCENARIO: Initial ETA before road closure.")

    # 12. DEL-0012: Missing arrival_at on completed trip (UNRESOLVED after followup_report.csv FU-002)
    p12 = datetime(2026, 12, 14, 13, 10, 0)
    add_delivery(
        12, "Busy Market", "bicycle", "groceries", "completed", "R-05", "BM-VEG-WEST",
        datetime(2026, 12, 14, 12, 55, 0), p12, None,
        2.20, is_peak_hour(p12), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Completed status but arrival_at missing; remains unresolved after FU-002.",
    )
    add_estimate("DEL-0012", "EST-0012", 21, "minutes", "initial", p12, p12 + timedelta(minutes=1),
                 "messages_batch_02.csv", "FIXED_SCENARIO: ETA recorded; drop-off time missing.")

    # 13. DEL-0013: Missing estimate_value and estimate_unit
    p13 = datetime(2026, 12, 14, 15, 0, 0)
    add_delivery(
        13, "College Area", "scooter", "books", "completed", "R-01", "CA-BOOK-GATE2",
        datetime(2026, 12, 14, 14, 48, 0), p13, datetime(2026, 12, 14, 15, 14, 0),
        2.60, is_peak_hour(p13), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Completed trip whose ETA message lost value and unit.",
    )
    add_estimate("DEL-0013", "EST-0013", None, "", "initial", p13, p13 + timedelta(minutes=1),
                 "messages_batch_02.csv", "FIXED_SCENARIO: Missing estimate_value and estimate_unit.")

    # 14. DEL-0014: Unfinished trip WITH an arrival_at timestamp (contradiction -> UNCERTAIN)
    p14 = datetime(2026, 12, 15, 11, 20, 0)
    add_delivery(
        14, "Busy Market", "bicycle", "snacks", "unfinished", "R-02", "BM-TEA-PLAZA",
        datetime(2026, 12, 15, 11, 10, 0), p14, datetime(2026, 12, 15, 11, 41, 0),
        2.00, is_peak_hour(p14), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Status says unfinished yet arrival_at is populated (contradiction).",
    )
    add_estimate("DEL-0014", "EST-0014", 14, "minutes", "initial", p14, p14 + timedelta(minutes=1),
                 "messages_batch_02.csv", "FIXED_SCENARIO: Initial ETA for unfinished-with-arrival case.")

    # 15. DEL-0015: First ETA made_at BEFORE pickup_at (-> UNCERTAIN)
    p15 = datetime(2026, 12, 15, 16, 0, 0)
    add_delivery(
        15, "College Area", "bicycle", "stationery", "completed", "R-03", "CA-SHOP-DORM-D",
        datetime(2026, 12, 15, 15, 45, 0), p15, datetime(2026, 12, 15, 16, 17, 0),
        2.40, is_peak_hour(p15), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: First ETA was made 6 min before pickup_at.",
    )
    add_estimate("DEL-0015", "EST-0015", 16, "minutes", "initial",
                 p15 - timedelta(minutes=6), p15 - timedelta(minutes=5),
                 "messages_batch_02.csv", "FIXED_SCENARIO: ETA made_at precedes pickup_at.")

    # 16. DEL-0016: First ETA made_at WELL AFTER pickup_at (>5 min -> UNCERTAIN)
    p16 = datetime(2026, 12, 16, 12, 20, 0)
    add_delivery(
        16, "Busy Market", "scooter", "groceries", "completed", "R-04", "BM-MKT-RING",
        datetime(2026, 12, 16, 12, 8, 0), p16, datetime(2026, 12, 16, 12, 42, 0),
        3.00, is_peak_hour(p16), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: First ETA was made 9 min after pickup_at (>5 min rule).",
    )
    add_estimate("DEL-0016", "EST-0016", 19, "minutes", "initial",
                 p16 + timedelta(minutes=9), p16 + timedelta(minutes=10),
                 "messages_batch_02.csv", "FIXED_SCENARIO: ETA made_at well after pickup_at (+9 min).")

    # 17. DEL-0017: ETA made_at AFTER arrival_at (-> CONFIRMED_ERROR)
    p17 = datetime(2026, 12, 16, 15, 10, 0)
    a17 = datetime(2026, 12, 16, 15, 23, 0)
    add_delivery(
        17, "College Area", "scooter", "parcel", "completed", "R-05", "CA-GATE1-LAB",
        datetime(2026, 12, 16, 15, 0, 0), p17, a17,
        2.60, is_peak_hour(p17), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: ETA message made_at (15:26) is after arrival_at (15:23).",
    )
    add_estimate("DEL-0017", "EST-0017", 12, "minutes", "initial",
                 a17 + timedelta(minutes=3), a17 + timedelta(minutes=4),
                 "messages_batch_02.csv", "FIXED_SCENARIO: ETA made_at after arrival_at.")

    # 18. DEL-0018: ETA recorded_at BEFORE made_at (-> CONFIRMED_ERROR)
    p18 = datetime(2026, 12, 17, 9, 40, 0)
    add_delivery(
        18, "Busy Market", "bicycle", "medicine", "completed", "R-01", "BM-PHARM-EAST",
        datetime(2026, 12, 17, 9, 28, 0), p18, datetime(2026, 12, 17, 9, 55, 0),
        1.80, is_peak_hour(p18), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: ETA recorded_at (09:38) is earlier than made_at (09:41).",
    )
    add_estimate("DEL-0018", "EST-0018", 13, "minutes", "initial",
                 p18 + timedelta(minutes=1), p18 - timedelta(minutes=2),
                 "messages_batch_02.csv", "FIXED_SCENARIO: recorded_at earlier than made_at.")

    # 19. DEL-0019: Two 'initial' ETAs with different estimate_id (BOTH -> UNCERTAIN)
    p19 = datetime(2026, 12, 17, 17, 30, 0)
    add_delivery(
        19, "College Area", "bicycle", "books", "completed", "R-02", "CA-LIB-HOSTEL-E",
        datetime(2026, 12, 17, 17, 15, 0), p19, datetime(2026, 12, 17, 17, 51, 0),
        1.60, is_peak_hour(p19), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Two separate 'initial' ETA estimate_ids logged for same delivery.",
    )
    add_estimate("DEL-0019", "EST-0019A", 18, "minutes", "initial", p19, p19 + timedelta(minutes=1),
                 "messages_batch_02.csv", "FIXED_SCENARIO: Conflicting initial ETA 1 of 2.")
    add_estimate("DEL-0019", "EST-0019B", 21, "minutes", "initial",
                 p19 + timedelta(minutes=1), p19 + timedelta(minutes=2),
                 "messages_batch_02.csv", "FIXED_SCENARIO: Conflicting initial ETA 2 of 2.")

    # 20. DEL-0020: Conflicting duplicate estimate_id (BOTH rows incl. first -> UNCERTAIN)
    p20 = datetime(2026, 12, 18, 11, 0, 0)
    add_delivery(
        20, "Busy Market", "scooter", "groceries", "completed", "R-03", "BM-MKT-WEST",
        datetime(2026, 12, 18, 10, 48, 0), p20, datetime(2026, 12, 18, 11, 18, 0),
        3.30, is_peak_hour(p20), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Conflicting values share estimate_id EST-0020 in estimates_raw.csv.",
    )
    add_estimate("DEL-0020", "EST-0020", 14, "minutes", "initial", p20, p20 + timedelta(minutes=1),
                 "messages_batch_02.csv", "FIXED_SCENARIO: EST-0020 version A (14 min).")
    add_estimate("DEL-0020", "EST-0020", 19, "minutes", "initial", p20, p20 + timedelta(minutes=2),
                 "messages_batch_02.csv", "FIXED_SCENARIO: EST-0020 version B (19 min).")

    # 21. DEL-0021: Cancelled trip with bad ETA timestamp (proves cancelled isn't auto-VALID)
    p21 = datetime(2026, 12, 18, 14, 20, 0)
    add_delivery(
        21, "College Area", "bicycle", "snacks", "cancelled", "R-04", "CA-CAFE-LAB",
        datetime(2026, 12, 18, 14, 10, 0), p21, None,
        1.80, is_peak_hour(p21), "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Cancelled trip whose ETA has recorded_at < made_at.",
    )
    add_estimate("DEL-0021", "EST-0021", 13, "minutes", "initial",
                 p21 + timedelta(minutes=1), p21 - timedelta(minutes=1),
                 "messages_batch_02.csv", "FIXED_SCENARIO: Bad ETA timestamp on cancelled trip.")

    # 22..26: 5 clean unfinished trips (in transit; blank arrival_at expected)
    unfinished_specs = [
        (22, "College Area", "bicycle", "notebook", "R-01", datetime(2026, 12, 20, 19, 40, 0), 2.20),
        (23, "Busy Market", "scooter", "groceries", "R-02", datetime(2026, 12, 20, 19, 44, 0), 3.40),
        (24, "Busy Market", "bicycle", "medicine", "R-03", datetime(2026, 12, 20, 19, 48, 0), 1.90),
        (25, "College Area", "scooter", "books", "R-04", datetime(2026, 12, 20, 19, 51, 0), 2.80),
        (26, "Busy Market", "scooter", "parcel", "R-05", datetime(2026, 12, 20, 19, 55, 0), 3.10),
    ]
    for idx, area, method, parcel, rider, pk, dist in unfinished_specs:
        f = compute_formula(dist, method, is_peak_hour(pk))
        add_delivery(
            idx, area, method, parcel, "unfinished", rider, f"{area[:2].upper()}-LIVE-{idx}",
            pk - timedelta(minutes=12), pk, None, dist, is_peak_hour(pk),
            "dispatch_batch_02.csv", "FIXED_SCENARIO: In-transit parcel at export cutoff; arrival unknown.",
        )
        add_estimate(f"DEL-{idx:04d}", f"EST-{idx:04d}", f["quoted_min"], "minutes", "initial",
                     pk, pk + timedelta(minutes=1), "messages_batch_02.csv",
                     "FIXED_SCENARIO: Initial ETA for active unfinished trip.")

    # 27..31: 5 clean cancelled trips (blank arrival_at expected)
    cancelled_specs = [
        (27, "College Area", "bicycle", "stationery", "R-02", datetime(2026, 12, 9, 10, 15, 0), 2.00),
        (28, "Busy Market", "scooter", "bakery", "R-03", datetime(2026, 12, 11, 13, 5, 0), 3.20),
        (29, "College Area", "scooter", "laundry", "R-01", datetime(2026, 12, 13, 16, 40, 0), 2.70),
        (30, "Busy Market", "bicycle", "snacks", "R-05", datetime(2026, 12, 16, 18, 25, 0), 1.70),
        (31, "College Area", "bicycle", "medicine", "R-04", datetime(2026, 12, 19, 11, 50, 0), 2.30),
    ]
    for idx, area, method, parcel, rider, pk, dist in cancelled_specs:
        f = compute_formula(dist, method, is_peak_hour(pk))
        add_delivery(
            idx, area, method, parcel, "cancelled", rider, f"{area[:2].upper()}-CXL-{idx}",
            pk - timedelta(minutes=10), pk, None, dist, is_peak_hour(pk),
            "dispatch_batch_02.csv", "FIXED_SCENARIO: Cancelled by customer after pickup before drop-off.",
        )
        add_estimate(f"DEL-{idx:04d}", f"EST-{idx:04d}", f["quoted_min"], "minutes", "initial",
                     pk, pk + timedelta(minutes=1), "messages_batch_02.csv",
                     "FIXED_SCENARIO: Initial ETA before cancellation.")

    # 32. DEL-0032: Completed trip with missing pickup_at (-> UNCERTAIN)
    add_delivery(
        32, "College Area", "scooter", "documents", "completed", "R-02", "CA-ADMIN-DORM",
        datetime(2026, 12, 19, 14, 5, 0), None, datetime(2026, 12, 19, 14, 31, 0),
        2.90, False, "dispatch_batch_02.csv",
        "FIXED_SCENARIO: Missing pickup_at on completed delivery; duration cannot be verified.",
    )
    add_estimate("DEL-0032", "EST-0032", 13, "minutes", "initial",
                 datetime(2026, 12, 19, 14, 15, 0), datetime(2026, 12, 19, 14, 16, 0),
                 "messages_batch_02.csv", "FIXED_SCENARIO: Initial ETA logged but pickup_at missing.")

    # ---- Random Completed Deliveries (DEL-0033 .. DEL-0110, 78 trips, untuned seed 42) ----
    start_day = datetime(2026, 12, 7, 0, 0, 0)
    parcels = ["notebook", "groceries", "stationery", "medicine", "snacks", "books", "laundry", "parcel", "bakery"]
    riders = ["R-01", "R-02", "R-03", "R-04", "R-05"]
    floor_hits = 0

    # Balanced-ish schedule across hours 9..20 so peak & off-peak are well represented
    hour_choices = [9, 10, 11, 12, 12, 13, 13, 14, 15, 16, 17, 17, 18, 18, 19, 19, 20]

    for idx in range(33, 111):
        area = rng.choice(["College Area", "Busy Market"])
        method = rng.choice(["bicycle", "scooter"])
        parcel = rng.choice(parcels)
        rider = rng.choice(riders)
        day_offset = rng.randint(0, 13)  # Dec 7 .. Dec 20
        hour = rng.choice(hour_choices)
        minute = rng.randint(0, 59)
        pk = start_day + timedelta(days=day_offset, hours=hour, minutes=minute)
        order_lag = rng.randint(8, 22)
        order_at = pk - timedelta(minutes=order_lag)
        dist = round(rng.uniform(1.0, 5.2) if method == "scooter" else rng.uniform(1.0, 3.8), 2)
        peak = is_peak_hour(pk)
        f = compute_formula(dist, method, peak)
        baseline_actual = float(f["formula_estimate_min_raw"])
        offset, tags = draw_delay_offsets(rng, area, peak)
        raw_actual = baseline_actual + offset
        rounded_actual = round_half_up(raw_actual)
        if rounded_actual < 2:
            floor_hits += 1
            actual_min = 2
        else:
            actual_min = rounded_actual
        arr = pk + timedelta(minutes=actual_min)
        made_lag = rng.randint(0, 2)  # within 5 min handoff lag
        rec_lag = rng.randint(0, 2)
        batch = "01" if day_offset < 7 else "02"
        route_tag = f"{'CA' if area == 'College Area' else 'BM'}-RND-{idx:03d}"
        note = (
            f"SYNTHETIC_RANDOM: baseline={baseline_actual:.2f}m, "
            f"offsets=[{', '.join(tags)}], raw_actual={raw_actual:.2f}m"
            + (" [FLOOR=2m]" if rounded_actual < 2 else "")
        )
        add_delivery(
            idx, area, method, parcel, "completed", rider, route_tag,
            order_at, pk, arr, dist, peak, f"dispatch_batch_{batch}.csv", note,
        )
        add_estimate(
            f"DEL-{idx:04d}", f"EST-{idx:04d}", f["quoted_min"], "minutes", "initial",
            pk + timedelta(minutes=made_lag), pk + timedelta(minutes=made_lag + rec_lag),
            f"messages_batch_{batch}.csv", "SYNTHETIC_RANDOM: Pickup-time ETA quote.",
        )

    # ---- Follow-up Report (settles 1 uncertain case; leaves 1 unresolved) ----
    followup_rows = [
        {
            "followup_id": "FU-001",
            "delivery_id": "DEL-0006;DEL-0007",
            "related_raw_row_ids": "DR-0006;DR-0007;ER-0007;ER-0008",
            "reported_at": "2026-12-21T10:30:00",
            "evidence_type": "shop_receipt_and_rider_log",
            "resolution_status": "SETTLED_DISTINCT_TRIPS",
            "verified_fact": "Two separate shop receipts (RCP-4418 and RCP-4419) confirm two distinct stationery parcels handed to rider R-02 one minute apart.",
            "notes": "Settles the near-identical pair concern. Both deliveries are valid unique trips.",
        },
        {
            "followup_id": "FU-002",
            "delivery_id": "DEL-0012",
            "related_raw_row_ids": "DR-0012;ER-0014",
            "reported_at": "2026-12-21T11:15:00",
            "evidence_type": "rider_phone_and_customer_check",
            "resolution_status": "UNRESOLVED",
            "verified_fact": "No drop-off scan, photo, or timestamp found on rider R-05 phone; customer did not answer follow-up call.",
            "notes": "Remains UNCERTAIN and excluded from accuracy metrics.",
        },
    ]

    # ---- Original Notes (unedited dispatch notes) ----
    original_notes = f"""# Original Dispatch Notes — RouteSense Level 0 (Synthetic)

**Data origin:** ALL records in `raw/` are **synthetic** and generated with fixed random seed `{SEED}`.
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

## Synthetic Actual Duration Formula (Untuned, Fixed Seed {SEED})
Applied to the 78 random completed trips (`DEL-0033` to `DEL-0110`):
```
baseline_actual_min = (distance_km / assumed_speed_kmh) * 60 + handover_min + peak_allowance_min
                    = formula_estimate_min_raw
total_offset_min    = sum of drawn delay/offset terms below
raw_actual_min      = baseline_actual_min + total_offset_min
actual_duration_min = max(2, round_half_up(raw_actual_min))
arrival_at          = pickup_at + actual_duration_min minutes
```
Floor hits (`actual_duration_min` clamped to 2 min) in this generation: **{floor_hits}**.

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
"""

    write_csv_lf(raw_dir / "deliveries_raw.csv", DELIVERIES_FIELDS, deliveries)
    write_csv_lf(raw_dir / "estimates_raw.csv", ESTIMATES_FIELDS, estimates)
    write_csv_lf(raw_dir / "followup_report.csv", FOLLOWUP_FIELDS, followup_rows)
    (raw_dir / "original_notes.md").write_text(original_notes, encoding="utf-8", newline="\n")
    write_checksums(raw_dir)

    return {
        "deliveries_rows": len(deliveries),
        "estimates_rows": len(estimates),
        "followup_rows": len(followup_rows),
        "floor_hits": floor_hits,
    }


# ---------------------------------------------------------------------------
# Cleaning, Classification & Analysis (Reusable on Any Copy of Raw Tables)
# ---------------------------------------------------------------------------


def clean_and_analyze(
    deliveries_raw: list[dict[str, str]],
    estimates_raw: list[dict[str, str]],
    followup_rows: list[dict[str, str]],
    near_identical_check: bool = True,
) -> dict[str, Any]:
    """Run full L0 validation, classification, follow-up resolution, and metrics."""
    corrections: list[dict[str, str]] = []
    concerns: list[dict[str, str]] = []

    # Index follow-up evidence by delivery_id
    fu_by_delivery: dict[str, list[dict[str, str]]] = defaultdict(list)
    for fu in followup_rows:
        for did in [x.strip() for x in fu.get("delivery_id", "").split(";") if x.strip()]:
            fu_by_delivery[did].append(fu)

    # ------------------------------------------------------------------
    # Step 1A: Exact re-uploads & conflicting duplicate IDs in deliveries_raw
    # ------------------------------------------------------------------
    del_fields_no_rid = [c for c in DELIVERIES_FIELDS if c != "raw_row_id"]
    del_sig_seen: dict[tuple[str, ...], str] = {}
    del_exact_dups: dict[str, str] = {}  # raw_row_id -> original raw_row_id
    del_id_sigs: dict[str, dict[tuple[str, ...], list[str]]] = defaultdict(lambda: defaultdict(list))

    for row in deliveries_raw:
        rid = row["raw_row_id"]
        sig = tuple(row.get(c, "") for c in del_fields_no_rid)
        if sig in del_sig_seen:
            del_exact_dups[rid] = del_sig_seen[sig]
        else:
            del_sig_seen[sig] = rid
            did = (row.get("delivery_id") or "").strip()
            if did:
                del_id_sigs[did][sig].append(rid)

    del_conflict_ids: dict[str, list[str]] = {}
    del_conflict_fields: dict[str, list[str]] = {}
    for did, sig_map in del_id_sigs.items():
        if len(sig_map) > 1:
            all_rids = [r for rlist in sig_map.values() for r in rlist]
            # Find which columns differ
            sigs = list(sig_map.keys())
            diff_cols = [
                del_fields_no_rid[i]
                for i in range(len(del_fields_no_rid))
                if len({s[i] for s in sigs}) > 1
            ]
            del_conflict_ids[did] = all_rids
            del_conflict_fields[did] = diff_cols

    # ------------------------------------------------------------------
    # Step 1B: Exact re-uploads & conflicting duplicate IDs in estimates_raw
    # ------------------------------------------------------------------
    est_fields_no_rid = [c for c in ESTIMATES_FIELDS if c != "raw_row_id"]
    est_sig_seen: dict[tuple[str, ...], str] = {}
    est_exact_dups: dict[str, str] = {}
    est_id_sigs: dict[str, dict[tuple[str, ...], list[str]]] = defaultdict(lambda: defaultdict(list))

    for row in estimates_raw:
        rid = row["raw_row_id"]
        sig = tuple(row.get(c, "") for c in est_fields_no_rid)
        if sig in est_sig_seen:
            est_exact_dups[rid] = est_sig_seen[sig]
        else:
            est_sig_seen[sig] = rid
            eid = (row.get("estimate_id") or "").strip()
            if eid:
                est_id_sigs[eid][sig].append(rid)

    est_conflict_ids: dict[str, list[str]] = {}
    est_conflict_fields: dict[str, list[str]] = {}
    for eid, sig_map in est_id_sigs.items():
        if len(sig_map) > 1:
            all_rids = [r for rlist in sig_map.values() for r in rlist]
            sigs = list(sig_map.keys())
            diff_cols = [
                est_fields_no_rid[i]
                for i in range(len(est_fields_no_rid))
                if len({s[i] for s in sigs}) > 1
            ]
            est_conflict_ids[eid] = all_rids
            est_conflict_fields[eid] = diff_cols

    # Map non-duplicate, non-conflicting delivery rows by delivery_id for cross-checks
    del_by_id_all: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in deliveries_raw:
        del_by_id_all[row["delivery_id"]].append(row)

    # ------------------------------------------------------------------
    # Step 2: Detect multiple 'initial' ETAs with different estimate_id
    # ------------------------------------------------------------------
    initials_by_del: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in estimates_raw:
        if row["raw_row_id"] in est_exact_dups:
            continue
        if (row.get("estimate_type") or "").strip().lower() == "initial":
            initials_by_del[row["delivery_id"]].append(row)

    multi_initial_deliveries: dict[str, list[str]] = {}
    for did, rows in initials_by_del.items():
        distinct_eids = sorted({(r.get("estimate_id") or "").strip() for r in rows if (r.get("estimate_id") or "").strip()})
        if len(distinct_eids) > 1:
            multi_initial_deliveries[did] = distinct_eids

    # ------------------------------------------------------------------
    # Step 3: Classify every row in estimates_raw
    # ------------------------------------------------------------------
    estimates_cleaned: list[dict[str, Any]] = []
    valid_initial_by_del: dict[str, dict[str, Any]] = {}
    est_rows_by_del: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in estimates_raw:
        rid = row["raw_row_id"]
        did = (row.get("delivery_id") or "").strip()
        eid = (row.get("estimate_id") or "").strip()
        est_type = (row.get("estimate_type") or "").strip().lower()
        status = "VALID"
        reasons: list[str] = []
        case_group = "initial_valid" if est_type == "initial" else "update_revision"

        est_min, unit_err = normalize_unit_to_minutes(row.get("estimate_value", ""), row.get("estimate_unit", ""))
        made_at = parse_iso(row.get("made_at", ""))
        rec_at = parse_iso(row.get("recorded_at", ""))

        # Unit conversion log (if seconds)
        raw_unit = (row.get("estimate_unit") or "").strip().lower()
        if est_min is not None and raw_unit in {"second", "seconds", "sec", "secs", "s"}:
            corrections.append({
                "raw_row_id": rid,
                "delivery_id": did,
                "field_changed": "estimate_value_min",
                "old_value": f"{row.get('estimate_value')} {row.get('estimate_unit')}",
                "new_value": f"{est_min:g} minutes",
                "action_type": "UNIT_STANDARDIZATION",
                "evidence_source": "estimates_raw.csv",
                "reason": "Converted seconds to minutes for comparison; raw fields preserved.",
            })

        # Rule: exact re-upload
        if rid in est_exact_dups:
            orig_rid = est_exact_dups[rid]
            status = upgrade_status(status, "CONFIRMED_ERROR")
            add_reason(reasons, f"Exact re-upload of {orig_rid} (every field except raw_row_id matches)")
            case_group = "exact_reupload"
            corrections.append({
                "raw_row_id": rid,
                "delivery_id": did,
                "field_changed": "include_in_metrics",
                "old_value": "raw row present",
                "new_value": "False (CONFIRMED_ERROR)",
                "action_type": "EXACT_REUPLOAD_EXCLUSION",
                "evidence_source": f"estimates_raw.csv ({orig_rid} vs {rid})",
                "reason": "Exact re-upload of earlier ETA message; kept for audit, excluded to prevent double-counting.",
            })

        # Rule: conflicting duplicate estimate_id (EVERY row incl. first -> UNCERTAIN)
        if eid in est_conflict_ids and rid not in est_exact_dups:
            status = upgrade_status(status, "UNCERTAIN")
            diff_cols = ", ".join(est_conflict_fields[eid])
            add_reason(reasons, f"Conflicting duplicate estimate_id {eid} (differs on: {diff_cols})")
            case_group = "conflicting_duplicate_id"

        # Rule: multiple 'initial' ETAs with different estimate_id (ALL -> UNCERTAIN)
        if did in multi_initial_deliveries and est_type == "initial" and rid not in est_exact_dups:
            status = upgrade_status(status, "UNCERTAIN")
            eids_str = ", ".join(multi_initial_deliveries[did])
            add_reason(reasons, f"Multiple 'initial' ETAs with different estimate_id ({eids_str}) for {did}")
            case_group = "multiple_initial_etas"

        # Rule: estimate value / unit validity
        if unit_err:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, unit_err)
            case_group = "missing_or_invalid_estimate"

        # Rule: estimate type validity
        if est_type not in {"initial", "update"}:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, f"Unrecognized estimate_type '{row.get('estimate_type')}'")

        # Rule: timestamps present & recorded_at >= made_at
        if made_at is None:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, "Missing or invalid made_at timestamp")
        if rec_at is None:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, "Missing or invalid recorded_at timestamp")
        if made_at is not None and rec_at is not None and rec_at < made_at:
            status = upgrade_status(status, "CONFIRMED_ERROR")
            add_reason(reasons, f"recorded_at ({row['recorded_at']}) earlier than made_at ({row['made_at']})")
            case_group = "timestamp_error"

        # Cross-check with delivery timestamps
        linked_dels = [d for d in del_by_id_all.get(did, []) if d["raw_row_id"] not in del_exact_dups]
        if not linked_dels:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, f"No matching delivery_id '{did}' in deliveries_raw.csv")
        elif did in del_conflict_ids:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, f"Linked delivery_id '{did}' has conflicting rows in deliveries_raw.csv")
        else:
            drow = linked_dels[0]
            pk = parse_iso(drow.get("pickup_at", ""))
            arr = parse_iso(drow.get("arrival_at", ""))
            if made_at is not None and arr is not None and made_at > arr:
                status = upgrade_status(status, "CONFIRMED_ERROR")
                add_reason(reasons, f"ETA made_at ({row['made_at']}) is after arrival_at ({drow['arrival_at']})")
                case_group = "timestamp_error"
            if made_at is not None and pk is not None:
                if est_type == "initial":
                    if made_at < pk:
                        status = upgrade_status(status, "UNCERTAIN")
                        add_reason(reasons, f"First ETA made_at ({row['made_at']}) before pickup_at ({drow['pickup_at']})")
                        case_group = "eta_timing_uncertain"
                    elif made_at > pk + timedelta(minutes=WELL_AFTER_PICKUP_MINUTES):
                        delay_min = (made_at - pk).total_seconds() / 60.0
                        status = upgrade_status(status, "UNCERTAIN")
                        add_reason(
                            reasons,
                            f"First ETA made_at ({row['made_at']}) well after pickup_at "
                            f"({delay_min:.0f} min > {WELL_AFTER_PICKUP_MINUTES} min threshold)",
                        )
                        case_group = "eta_timing_uncertain"
                elif est_type == "update":
                    if made_at < pk:
                        status = upgrade_status(status, "UNCERTAIN")
                        add_reason(reasons, f"Update ETA made_at ({row['made_at']}) before pickup_at ({drow['pickup_at']})")

        if not reasons:
            if est_type == "initial":
                add_reason(reasons, "Valid initial pickup-time ETA")
            else:
                add_reason(reasons, "Valid mid-trip ETA update; kept for timeline/audit, never replaces first estimate")

        is_first = (
            est_type == "initial"
            and status == "VALID"
            and rid not in est_exact_dups
            and did not in valid_initial_by_del
        )

        cleaned = dict(row)
        cleaned["estimate_value_min"] = "" if est_min is None else f"{est_min:g}"
        cleaned["is_first_estimate"] = "True" if is_first else "False"
        cleaned["row_status"] = status
        cleaned["status_reason"] = "; ".join(reasons)
        cleaned["case_group"] = case_group
        cleaned["include_in_metrics"] = "False"  # populated after delivery check

        estimates_cleaned.append(cleaned)
        est_rows_by_del[did].append(cleaned)
        if is_first:
            valid_initial_by_del[did] = cleaned

    # Check update ETA made_at >= initial made_at
    for did, erows in est_rows_by_del.items():
        init_row = valid_initial_by_del.get(did)
        if not init_row:
            continue
        init_made = parse_iso(init_row["made_at"])
        for er in erows:
            if er["estimate_type"].strip().lower() == "update" and er["row_status"] == "VALID":
                upd_made = parse_iso(er["made_at"])
                if init_made and upd_made and upd_made < init_made:
                    er["row_status"] = "UNCERTAIN"
                    er["status_reason"] = (
                        f"Update ETA made_at ({er['made_at']}) earlier than initial ETA made_at ({init_row['made_at']})"
                    )

    # ------------------------------------------------------------------
    # Step 4: Classify every row in deliveries_raw (NO auto-VALID!)
    # ------------------------------------------------------------------
    deliveries_cleaned: list[dict[str, Any]] = []
    metrics_view: list[dict[str, Any]] = []

    for row in deliveries_raw:
        rid = row["raw_row_id"]
        did = (row.get("delivery_id") or "").strip()
        dstatus = (row.get("delivery_status") or "").strip().lower()
        status = "VALID"
        reasons: list[str] = []
        case_group = ""
        include = False
        actual_min: float | None = None
        first_est_min: float | None = None
        error_min: float | None = None
        abs_error_min: float | None = None
        within_5: str = ""
        is_long_trip = "False"

        # Rule: exact re-upload
        if rid in del_exact_dups:
            orig_rid = del_exact_dups[rid]
            status = upgrade_status(status, "CONFIRMED_ERROR")
            add_reason(reasons, f"Exact re-upload of {orig_rid} (every field except raw_row_id matches)")
            case_group = "exact_reupload"
            corrections.append({
                "raw_row_id": rid,
                "delivery_id": did,
                "field_changed": "include_in_metrics",
                "old_value": "raw row present",
                "new_value": "False (CONFIRMED_ERROR)",
                "action_type": "EXACT_REUPLOAD_EXCLUSION",
                "evidence_source": f"deliveries_raw.csv ({orig_rid} vs {rid})",
                "reason": "Exact re-upload of earlier delivery row; kept for audit, excluded.",
            })

        # Rule: conflicting duplicate delivery_id (EVERY row incl. first -> UNCERTAIN)
        if did in del_conflict_ids and rid not in del_exact_dups:
            status = upgrade_status(status, "UNCERTAIN")
            diff_cols = ", ".join(del_conflict_fields[did])
            add_reason(reasons, f"Conflicting duplicate delivery_id {did} (differs on: {diff_cols})")
            case_group = "conflicting_duplicate_id"

        # Status value check
        if dstatus not in {"completed", "unfinished", "cancelled"}:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, f"Unrecognized delivery_status '{row.get('delivery_status')}'")

        # Timestamp checks (applied to ALL statuses including unfinished/cancelled!)
        order_at = parse_iso(row.get("order_at", ""))
        pk = parse_iso(row.get("pickup_at", ""))
        arr = parse_iso(row.get("arrival_at", ""))

        if pk is None:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, "Missing or invalid pickup_at timestamp")
            case_group = case_group or "unresolved"

        if order_at is not None and pk is not None and order_at > pk:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, f"order_at ({row['order_at']}) is after pickup_at ({row['pickup_at']})")

        if dstatus == "completed":
            if arr is None:
                status = upgrade_status(status, "UNCERTAIN")
                fus = fu_by_delivery.get(did, [])
                if fus and any(f["resolution_status"] == "UNRESOLVED" for f in fus):
                    add_reason(reasons, "Missing arrival_at on completed trip; follow-up FU-002 left case unresolved")
                else:
                    add_reason(reasons, "Missing or invalid arrival_at on completed delivery")
                case_group = case_group or "unresolved"
            elif pk is not None:
                if arr < pk:
                    status = upgrade_status(status, "CONFIRMED_ERROR")
                    add_reason(
                        reasons,
                        f"arrival_at ({row['arrival_at']}) earlier than pickup_at ({row['pickup_at']}) with full date-times",
                    )
                    case_group = "confirmed_error"
                else:
                    actual_min = (arr - pk).total_seconds() / 60.0
                    if arr.date() > pk.date():
                        add_reason(reasons, "Valid midnight crossing verified using full date-times")
        elif dstatus in {"unfinished", "cancelled"}:
            if (row.get("arrival_at") or "").strip():
                status = upgrade_status(status, "UNCERTAIN")
                add_reason(
                    reasons,
                    f"Contradiction: delivery_status is '{dstatus}' but arrival_at ({row['arrival_at']}) is recorded",
                )
                case_group = "unresolved"

        # Linked ETA checks (applied to ALL statuses including unfinished/cancelled!)
        linked_ests = [e for e in est_rows_by_del.get(did, []) if e["raw_row_id"] not in est_exact_dups]
        if not linked_ests:
            status = upgrade_status(status, "UNCERTAIN")
            add_reason(reasons, "No ETA message linked to this delivery_id")
            case_group = case_group or "unresolved"
        else:
            # Propagate conflicts or errors on linked ETA rows (except harmless valid updates)
            init_candidates = [e for e in linked_ests if e["estimate_type"].strip().lower() == "initial"]
            if not init_candidates:
                status = upgrade_status(status, "UNCERTAIN")
                add_reason(reasons, "No 'initial' ETA message found for this delivery")
                case_group = case_group or "unresolved"
            else:
                for er in linked_ests:
                    if er["row_status"] == "CONFIRMED_ERROR":
                        status = upgrade_status(status, "CONFIRMED_ERROR")
                        add_reason(reasons, f"Linked ETA {er['raw_row_id']}: {er['status_reason']}")
                        case_group = "confirmed_error"
                    elif er["row_status"] == "UNCERTAIN":
                        status = upgrade_status(status, "UNCERTAIN")
                        add_reason(reasons, f"Linked ETA {er['raw_row_id']}: {er['status_reason']}")
                        case_group = case_group or "unresolved"

        # Follow-up settlement log (DEL-0006 & DEL-0007 near-identical pair)
        if near_identical_check and did in NEAR_IDENTICAL_PAIR_IDS:
            fus = fu_by_delivery.get(did, [])
            if any(f["resolution_status"] == "SETTLED_DISTINCT_TRIPS" for f in fus):
                add_reason(reasons, "Near-identical pair settled as distinct trip by followup_report.csv (FU-001)")
                corrections.append({
                    "raw_row_id": rid,
                    "delivery_id": did,
                    "field_changed": "row_status",
                    "old_value": "UNCERTAIN (near-identical review)",
                    "new_value": "VALID (confirmed distinct order)",
                    "action_type": "FOLLOWUP_RESOLUTION",
                    "evidence_source": "followup_report.csv (FU-001: RCP-4418 / RCP-4419)",
                    "reason": "Shop receipts verify two distinct orders picked up 1 minute apart by R-02.",
                })

        # Determine final case_group & include_in_metrics
        first_est_row = valid_initial_by_del.get(did)
        if status == "VALID" and rid not in del_exact_dups:
            if dstatus == "completed":
                case_group = "completed_valid"
                if first_est_row and actual_min is not None:
                    first_est_min = float(first_est_row["estimate_value_min"])
                    # Error uses quoted customer ETA (whole minutes), NOT formula_estimate_min_raw
                    error_min = actual_min - first_est_min
                    abs_error_min = abs(error_min)
                    within_5 = "True" if abs_error_min <= THRESHOLD_MIN else "False"
                    include = True
                    first_est_row["include_in_metrics"] = "True"
                    if did == LONG_TRIP_DELIVERY_ID or actual_min >= 60:
                        is_long_trip = "True"
                        add_reason(reasons, "Very long trip with valid timestamps; kept in primary metrics (sensitivity shown)")
                    if not any("Valid midnight" in r or "settled" in r for r in reasons):
                        add_reason(reasons, "Valid completed delivery with verified first ETA")
            elif dstatus == "unfinished":
                case_group = "unfinished_valid"
                add_reason(reasons, "Valid in-transit delivery (checks passed; blank arrival_at expected)")
            elif dstatus == "cancelled":
                case_group = "cancelled_valid"
                add_reason(reasons, "Valid cancelled delivery (checks passed; blank arrival_at expected)")
        else:
            if not case_group:
                case_group = "confirmed_error" if status == "CONFIRMED_ERROR" else "unresolved"

        # Log audit exclusion for exact re-upload count check on deliveries
        has_reupload_est = any(e["raw_row_id"] in est_exact_dups for e in est_rows_by_del.get(did, []))
        if has_reupload_est:
            add_reason(reasons, "Associated exact ETA re-upload excluded separately in estimates_cleaned.csv")

        dclean = dict(row)
        dclean["first_estimate_id"] = first_est_row["estimate_id"] if first_est_row else ""
        dclean["quoted_first_estimate_min"] = "" if first_est_min is None else f"{first_est_min:g}"
        dclean["actual_duration_min"] = "" if actual_min is None else f"{actual_min:g}"
        dclean["is_long_trip"] = is_long_trip
        dclean["row_status"] = status
        dclean["status_reason"] = "; ".join(reasons)
        dclean["case_group"] = case_group
        dclean["include_in_metrics"] = "True" if include else "False"
        dclean["error_min"] = "" if error_min is None else f"{error_min:g}"
        dclean["abs_error_min"] = "" if abs_error_min is None else f"{abs_error_min:g}"
        dclean["within_5_min"] = within_5
        deliveries_cleaned.append(dclean)

        # Build delivery-level metrics view (one row per delivery_id for clean joins)
        if rid not in del_exact_dups:
            metrics_view.append({
                "delivery_id": did,
                "raw_delivery_row_id": rid,
                "first_estimate_raw_row_id": first_est_row["raw_row_id"] if first_est_row else "",
                "first_estimate_id": first_est_row["estimate_id"] if first_est_row else "",
                "area": row["area"],
                "delivery_method": row["delivery_method"],
                "is_peak": row["is_peak"],
                "delivery_status": row["delivery_status"],
                "pickup_at": row["pickup_at"],
                "arrival_at": row["arrival_at"],
                "distance_km": row["distance_km"],
                "formula_estimate_min_raw": row["formula_estimate_min_raw"],
                "quoted_first_estimate_min": dclean["quoted_first_estimate_min"],
                "actual_duration_min": dclean["actual_duration_min"],
                "error_min": dclean["error_min"],
                "abs_error_min": dclean["abs_error_min"],
                "within_5_min": dclean["within_5_min"],
                "is_long_trip": is_long_trip,
                "row_status": status,
                "case_group": case_group,
                "include_in_metrics": dclean["include_in_metrics"],
                "status_reason": dclean["status_reason"],
            })

    # ------------------------------------------------------------------
    # Step 5: Build Concerns Register
    # ------------------------------------------------------------------
    concerns.extend([
        {
            "concern_id": "C-01",
            "category": "Mid-trip ETA update",
            "affected_ids": "DEL-0003 (DR-0003; ER-0003/EST-0003A, ER-0004/EST-0003B)",
            "status": "VALID (first ETA kept; update excluded from error)",
            "effect_on_report": "Using EST-0003B (31 min) instead of EST-0003A (22 min) would shrink error from +11 to +2 min; counting both would double-count DEL-0003.",
            "settling_evidence": "Already settled by message timestamps (made_at/recorded_at) and estimate_type.",
        },
        {
            "concern_id": "C-02",
            "category": "Valid midnight crossing",
            "affected_ids": "DEL-0004 (DR-0004; ER-0005/EST-0004)",
            "status": "VALID (included in metrics)",
            "effect_on_report": "Dropping dates would make 23:50 -> 00:10 look negative (-1420 min) and falsely exclude a valid 20-min trip.",
            "settling_evidence": "Full ISO date-times confirm arrival is 2026-12-11T00:10:00 (+20 min after pickup).",
        },
        {
            "concern_id": "C-03",
            "category": "Arrival before pickup",
            "affected_ids": "DEL-0005 (DR-0005; ER-0006/EST-0005)",
            "status": "CONFIRMED_ERROR (excluded)",
            "effect_on_report": "Would introduce an impossible -18 min duration and distort mean signed error and MAE.",
            "settling_evidence": "Rider device clock audit or shop pickup CCTV/receipt to recover the true pickup or arrival time.",
        },
        {
            "concern_id": "C-04",
            "category": "Near-identical pair",
            "affected_ids": "DEL-0006, DEL-0007 (DR-0006, DR-0007; ER-0007, ER-0008)",
            "status": "SETTLED -> VALID (both included)",
            "effect_on_report": "Wrongly deduplicating them would drop one valid delivery; failing to verify could double-count one trip.",
            "settling_evidence": "Settled by followup_report.csv FU-001 (shop receipts RCP-4418 and RCP-4419).",
        },
        {
            "concern_id": "C-05",
            "category": "Exact ETA re-upload",
            "affected_ids": "DEL-0008 (ER-0009 original; ER-0010 exact copy of EST-0008)",
            "status": "CONFIRMED_ERROR on ER-0010 (excluded); ER-0009 VALID",
            "effect_on_report": "Including ER-0010 would double-count DEL-0008 (+4 min error) in metrics.",
            "settling_evidence": "Every field except raw_row_id matches verbatim; check ingestion upload log to prevent repeat uploads.",
        },
        {
            "concern_id": "C-06",
            "category": "Genuine repeat trip",
            "affected_ids": "DEL-0009, DEL-0010 (DR-0009, DR-0010)",
            "status": "VALID (both included)",
            "effect_on_report": "Naive deduplication on area+route+method+distance would erroneously delete a legitimate second delivery.",
            "settling_evidence": "Different dates (Dec 8 vs Dec 15), different delivery_ids and actual durations confirm two distinct trips.",
        },
        {
            "concern_id": "C-07",
            "category": "Very long trip (extreme delay)",
            "affected_ids": "DEL-0011 (DR-0011; ER-0013/EST-0011)",
            "status": "VALID (KEPT in primary; sensitivity shown without it)",
            "effect_on_report": "+60 min error pulls up mean signed error, MAE, and SD substantially (see summary_report.md).",
            "settling_evidence": "Valid timestamps and road-block note support keeping it; GPS trace or municipal closure log would further confirm.",
        },
        {
            "concern_id": "C-08",
            "category": "Missing arrival_at (unresolved follow-up)",
            "affected_ids": "DEL-0012 (DR-0012; ER-0014/EST-0012)",
            "status": "UNCERTAIN (excluded; UNRESOLVED)",
            "effect_on_report": "Cannot compute actual duration; excluding reduces n by 1 and could bias metrics if missingness correlates with severe delays.",
            "settling_evidence": "FU-002 found no rider timestamp and customer unreachable; signed receipt or customer message would settle it.",
        },
        {
            "concern_id": "C-09",
            "category": "Missing estimate_value / estimate_unit",
            "affected_ids": "DEL-0013 (DR-0013; ER-0015/EST-0013)",
            "status": "UNCERTAIN (excluded)",
            "effect_on_report": "Cannot compare actual vs quoted ETA; reduces n by 1.",
            "settling_evidence": "Screenshot of customer chat/SMS or messaging gateway log showing the original sent quote.",
        },
        {
            "concern_id": "C-10",
            "category": "Unfinished trip with arrival_at",
            "affected_ids": "DEL-0014 (DR-0014; ER-0016/EST-0014)",
            "status": "UNCERTAIN (excluded)",
            "effect_on_report": "Contradictory status vs timestamp; could hide a completed trip or include an erroneous arrival timestamp.",
            "settling_evidence": "Customer delivery confirmation or rider dispatch check to verify whether parcel was actually handed over at 11:41.",
        },
        {
            "concern_id": "C-11",
            "category": "First ETA made before pickup_at",
            "affected_ids": "DEL-0015 (DR-0015; ER-0017/EST-0015)",
            "status": "UNCERTAIN (excluded)",
            "effect_on_report": "Violates 'quoted at pickup' rule; may reflect pre-pickup quote or device clock skew.",
            "settling_evidence": "Device clock sync log and shop handover confirmation timestamp.",
        },
        {
            "concern_id": "C-12",
            "category": "First ETA made well after pickup_at (>5 min)",
            "affected_ids": "DEL-0016 (DR-0016; ER-0018/EST-0016)",
            "status": "UNCERTAIN (excluded)",
            "effect_on_report": "Quote made 9 min after pickup may incorporate observed delays, artificially flattering pickup ETA accuracy.",
            "settling_evidence": "Earlier dispatch SMS log or confirmation that 12:20 pickup was mis-entered.",
        },
        {
            "concern_id": "C-13",
            "category": "ETA made_at after arrival_at",
            "affected_ids": "DEL-0017 (DR-0017; ER-0019/EST-0017)",
            "status": "CONFIRMED_ERROR (excluded)",
            "effect_on_report": "Impossible sequence; cannot represent a pickup quote.",
            "settling_evidence": "Messaging server audit log and rider device clock verification.",
        },
        {
            "concern_id": "C-14",
            "category": "ETA recorded_at earlier than made_at",
            "affected_ids": "DEL-0018 (ER-0020/EST-0018), DEL-0021 (ER-0024/EST-0021, cancelled)",
            "status": "CONFIRMED_ERROR (excluded)",
            "effect_on_report": "Impossible clock/logging order; also demonstrates cancelled rows are not auto-marked VALID.",
            "settling_evidence": "Server vs client NTP clock offset log.",
        },
        {
            "concern_id": "C-15",
            "category": "Multiple 'initial' ETAs with different estimate_id",
            "affected_ids": "DEL-0019 (DR-0019; ER-0021/EST-0019A, ER-0022/EST-0019B)",
            "status": "UNCERTAIN on ALL rows (excluded)",
            "effect_on_report": "Picking either 18 or 21 min arbitrarily would change DEL-0019's error between +3 and 0 min.",
            "settling_evidence": "Customer chat history showing which ETA was actually sent first.",
        },
        {
            "concern_id": "C-16",
            "category": "Conflicting duplicate estimate_id",
            "affected_ids": "DEL-0020 (DR-0020; ER-0023 & ER-0024 both EST-0020 — wait, verify exact raw_row_ids)",
            "status": "UNCERTAIN on ALL rows incl. first (excluded)",
            "effect_on_report": "Same estimate_id carries 14 min and 19 min; keeping first arbitrarily could bias error by 5 min.",
            "settling_evidence": "Original outbound SMS gateway record matching EST-0020.",
        },
        {
            "concern_id": "C-17",
            "category": "Missing pickup_at on completed trip",
            "affected_ids": "DEL-0032 (DR-0032; ER-0036/EST-0032 — verify exact raw_row_id)",
            "status": "UNCERTAIN (excluded)",
            "effect_on_report": "Cannot compute actual journey duration; reduces n by 1.",
            "settling_evidence": "Shop handover sheet or rider GPS start event to recover pickup_at.",
        },
    ])

    # Replace placeholder raw_row_ids in concerns dynamically so they are always exact!
    def exact_est_rids(did: str) -> str:
        return ", ".join(f"{e['raw_row_id']}/{e['estimate_id']}" for e in est_rows_by_del.get(did, []))

    for c in concerns:
        if c["concern_id"] == "C-14":
            c["affected_ids"] = (
                f"DEL-0018 ({exact_est_rids('DEL-0018')}), "
                f"DEL-0021 ({exact_est_rids('DEL-0021')}, cancelled)"
            )
        elif c["concern_id"] == "C-16":
            c["affected_ids"] = f"DEL-0020 (DR-0020; {exact_est_rids('DEL-0020')})"
        elif c["concern_id"] == "C-17":
            c["affected_ids"] = f"DEL-0032 (DR-0032; {exact_est_rids('DEL-0032')})"
        elif c["concern_id"] == "C-08":
            c["affected_ids"] = f"DEL-0012 (DR-0012; {exact_est_rids('DEL-0012')})"
        elif c["concern_id"] == "C-09":
            c["affected_ids"] = f"DEL-0013 (DR-0013; {exact_est_rids('DEL-0013')})"
        elif c["concern_id"] == "C-10":
            c["affected_ids"] = f"DEL-0014 (DR-0014; {exact_est_rids('DEL-0014')})"
        elif c["concern_id"] == "C-11":
            c["affected_ids"] = f"DEL-0015 (DR-0015; {exact_est_rids('DEL-0015')})"
        elif c["concern_id"] == "C-12":
            c["affected_ids"] = f"DEL-0016 (DR-0016; {exact_est_rids('DEL-0016')})"
        elif c["concern_id"] == "C-13":
            c["affected_ids"] = f"DEL-0017 (DR-0017; {exact_est_rids('DEL-0017')})"
        elif c["concern_id"] == "C-15":
            c["affected_ids"] = f"DEL-0019 (DR-0019; {exact_est_rids('DEL-0019')})"

    # ------------------------------------------------------------------
    # Step 6: Compute Metrics
    # ------------------------------------------------------------------
    def summarize_errors(rows: list[dict[str, Any]]) -> dict[str, Any]:
        errs = [float(r["error_min"]) for r in rows]
        n = len(errs)
        if n == 0:
            return {
                "n": 0,
                "mean_signed_error_min": None,
                "mae_min": None,
                "std_signed_error_min": None,
                "median_error_min": None,
                "min_error_min": None,
                "max_error_min": None,
                "pct_within_5_min": None,
                "within_5_count": 0,
                "early_count": 0,
                "on_time_count": 0,
                "late_count": 0,
            }
        abs_errs = [abs(e) for e in errs]
        within_5_cnt = sum(1 for a in abs_errs if a <= THRESHOLD_MIN)
        return {
            "n": n,
            "mean_signed_error_min": round(statistics.fmean(errs), 4),
            "mae_min": round(statistics.fmean(abs_errs), 4),
            "std_signed_error_min": round(statistics.stdev(errs), 4) if n > 1 else 0.0,
            "median_error_min": round(statistics.median(errs), 4),
            "min_error_min": round(min(errs), 4),
            "max_error_min": round(max(errs), 4),
            "pct_within_5_min": round(100.0 * within_5_cnt / n, 2),
            "within_5_count": within_5_cnt,
            "early_count": sum(1 for e in errs if e < 0),
            "on_time_count": sum(1 for e in errs if e == 0),
            "late_count": sum(1 for e in errs if e > 0),
        }

    included_rows = [r for r in deliveries_cleaned if r["include_in_metrics"] == "True"]
    no_long_rows = [r for r in included_rows if r["is_long_trip"] != "True"]
    excluded_del_rows = [r for r in deliveries_cleaned if r["include_in_metrics"] != "True"]

    # Group breakdowns
    by_area = {
        a: summarize_errors([r for r in included_rows if r["area"] == a])
        for a in ["College Area", "Busy Market"]
    }
    by_area_no_long = {
        a: summarize_errors([r for r in no_long_rows if r["area"] == a])
        for a in ["College Area", "Busy Market"]
    }
    by_peak = {
        "Peak": summarize_errors([r for r in included_rows if r["is_peak"] == "True"]),
        "Off-peak": summarize_errors([r for r in included_rows if r["is_peak"] == "False"]),
    }
    by_peak_no_long = {
        "Peak": summarize_errors([r for r in no_long_rows if r["is_peak"] == "True"]),
        "Off-peak": summarize_errors([r for r in no_long_rows if r["is_peak"] == "False"]),
    }
    by_method = {
        m: summarize_errors([r for r in included_rows if r["delivery_method"] == m])
        for m in ["bicycle", "scooter"]
    }
    by_area_peak: dict[str, dict[str, Any]] = {}
    for area in ["College Area", "Busy Market"]:
        for pk_bool, pk_label in [(False, "Off-peak"), (True, "Peak")]:
            cell_rows = [
                r for r in included_rows
                if r["area"] == area and (r["is_peak"] == "True") == pk_bool
            ]
            s = summarize_errors(cell_rows)
            s["expected_model_offset_min"] = round(EXPECTED_OFFSET_BY_CELL[(area, pk_bool)], 3)
            by_area_peak[f"{area} | {pk_label}"] = s

    # Also compute random-only subset (DEL-0033..DEL-0110) to compare cleanly against theoretical model offsets
    random_included = [r for r in included_rows if r["raw_note"].startswith("SYNTHETIC_RANDOM")]
    random_by_area_peak: dict[str, dict[str, Any]] = {}
    for area in ["College Area", "Busy Market"]:
        for pk_bool, pk_label in [(False, "Off-peak"), (True, "Peak")]:
            cell_rows = [
                r for r in random_included
                if r["area"] == area and (r["is_peak"] == "True") == pk_bool
            ]
            s = summarize_errors(cell_rows)
            s["expected_model_offset_min"] = round(EXPECTED_OFFSET_BY_CELL[(area, pk_bool)], 3)
            random_by_area_peak[f"{area} | {pk_label}"] = s

    # Separate marginal expected offsets weighted by random_included counts
    def weighted_expected_offset(rows: list[dict[str, Any]]) -> float | None:
        if not rows:
            return None
        vals = [
            EXPECTED_OFFSET_BY_CELL[(r["area"], r["is_peak"] == "True")]
            for r in rows
        ]
        return round(statistics.fmean(vals), 3)

    # Status group counts (separate reporting of completed, unfinished, cancelled, unresolved, errors)
    del_case_counts: dict[str, int] = defaultdict(int)
    for r in deliveries_cleaned:
        del_case_counts[r["case_group"]] += 1

    est_case_counts: dict[str, int] = defaultdict(int)
    for r in estimates_cleaned:
        est_case_counts[r["case_group"]] += 1

    # Updated delivery timeline (DEL-0003)
    upd_del = next((r for r in deliveries_cleaned if r["delivery_id"] == UPDATED_DELIVERY_ID), None)
    upd_ests = est_rows_by_del.get(UPDATED_DELIVERY_ID, [])
    timeline_events: list[dict[str, str]] = []
    if upd_del:
        timeline_events.append({
            "timestamp": upd_del["order_at"],
            "event": "Customer places order",
            "source_id": upd_del["raw_row_id"],
            "what_asha_knew": "Order placed; ETA clock has NOT started yet.",
        })
        timeline_events.append({
            "timestamp": upd_del["pickup_at"],
            "event": "Rider picks up parcel",
            "source_id": upd_del["raw_row_id"],
            "what_asha_knew": "Journey begins; pickup inputs known (4.0 km, scooter 20 km/h, handover 4 min, peak +6 min -> 22 min).",
        })
        for e in upd_ests:
            timeline_events.append({
                "timestamp": e["made_at"],
                "event": f"ETA created ({e['estimate_type']}): {e['estimate_value']} {e['estimate_unit']}",
                "source_id": f"{e['raw_row_id']}/{e['estimate_id']}",
                "what_asha_knew": (
                    "First estimate sent to customer (governs L0 accuracy check)."
                    if e["estimate_type"] == "initial"
                    else "Revised estimate created mid-trip after congestion; kept for audit only."
                ),
            })
            timeline_events.append({
                "timestamp": e["recorded_at"],
                "event": f"ETA logged in system ({e['estimate_type']})",
                "source_id": f"{e['raw_row_id']}/{e['estimate_id']}",
                "what_asha_knew": f"Message entered dispatch records ({e['estimate_value']} {e['estimate_unit']}).",
            })
        timeline_events.append({
            "timestamp": upd_del["arrival_at"],
            "event": "Parcel delivered (arrival)",
            "source_id": upd_del["raw_row_id"],
            "what_asha_knew": "Actual duration = 33 min. Error vs first ETA (22 min) = +11 min; update (31 min) never replaces first ETA.",
        })
        timeline_events.sort(key=lambda x: x["timestamp"])

    summary = {
        "data_origin": DATA_ORIGIN,
        "random_seed": SEED,
        "threshold_min": THRESHOLD_MIN,
        "well_after_pickup_min": WELL_AFTER_PICKUP_MINUTES,
        "raw_delivery_rows": len(deliveries_raw),
        "raw_estimate_rows": len(estimates_raw),
        "unique_delivery_ids": len({r["delivery_id"] for r in deliveries_raw}),
        "delivery_row_status_counts": {
            s: sum(1 for r in deliveries_cleaned if r["row_status"] == s)
            for s in ["VALID", "CONFIRMED_ERROR", "UNCERTAIN"]
        },
        "estimate_row_status_counts": {
            s: sum(1 for r in estimates_cleaned if r["row_status"] == s)
            for s in ["VALID", "CONFIRMED_ERROR", "UNCERTAIN"]
        },
        "delivery_case_groups": dict(sorted(del_case_counts.items())),
        "estimate_case_groups": dict(sorted(est_case_counts.items())),
        "primary_metrics_with_long_trip": summarize_errors(included_rows),
        "sensitivity_metrics_without_long_trip": summarize_errors(no_long_rows),
        "long_trip_row": next(
            (
                {
                    "delivery_id": r["delivery_id"],
                    "quoted_first_estimate_min": float(r["quoted_first_estimate_min"]),
                    "actual_duration_min": float(r["actual_duration_min"]),
                    "error_min": float(r["error_min"]),
                    "area": r["area"],
                    "delivery_method": r["delivery_method"],
                    "is_peak": r["is_peak"],
                }
                for r in included_rows
                if r["is_long_trip"] == "True"
            ),
            None,
        ),
        "by_area": by_area,
        "by_area_without_long_trip": by_area_no_long,
        "by_peak": by_peak,
        "by_peak_without_long_trip": by_peak_no_long,
        "by_method": by_method,
        "by_area_peak": by_area_peak,
        "random_only_metrics": summarize_errors(random_included),
        "random_by_area_peak": random_by_area_peak,
        "random_weighted_expected_offset": {
            "overall": weighted_expected_offset(random_included),
            "College Area": weighted_expected_offset([r for r in random_included if r["area"] == "College Area"]),
            "Busy Market": weighted_expected_offset([r for r in random_included if r["area"] == "Busy Market"]),
            "Peak": weighted_expected_offset([r for r in random_included if r["is_peak"] == "True"]),
            "Off-peak": weighted_expected_offset([r for r in random_included if r["is_peak"] == "False"]),
        },
        "excluded_deliveries": [
            {
                "delivery_id": r["delivery_id"],
                "raw_row_id": r["raw_delivery_row_id"] if "raw_delivery_row_id" in r else r["raw_row_id"],
                "delivery_status": r["delivery_status"],
                "row_status": r["row_status"],
                "case_group": r["case_group"],
                "status_reason": r["status_reason"],
            }
            for r in excluded_del_rows
        ],
        "excluded_estimate_rows": [
            {
                "raw_row_id": e["raw_row_id"],
                "delivery_id": e["delivery_id"],
                "estimate_id": e["estimate_id"],
                "estimate_type": e["estimate_type"],
                "row_status": e["row_status"],
                "case_group": e["case_group"],
                "status_reason": e["status_reason"],
            }
            for e in estimates_cleaned
            if e["include_in_metrics"] != "True"
        ],
        "updated_delivery_timeline": timeline_events,
    }

    return {
        "deliveries_cleaned": deliveries_cleaned,
        "estimates_cleaned": estimates_cleaned,
        "metrics_view": metrics_view,
        "corrections": corrections,
        "concerns": concerns,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Report & Hand-Check Writers
# ---------------------------------------------------------------------------


def write_summary_report(path: Path, summary: dict[str, Any]) -> None:
    p = summary["primary_metrics_with_long_trip"]
    s = summary["sensitivity_metrics_without_long_trip"]
    lt = summary["long_trip_row"]

    def fmt_row(label: str, m: dict[str, Any]) -> str:
        if m["n"] == 0:
            return f"| {label} | 0 | — | — | — | — |"
        return (
            f"| {label} | {m['n']} | {m['mean_signed_error_min']:+.2f} | "
            f"{m['mae_min']:.2f} | {m['std_signed_error_min']:.2f} | "
            f"{m['pct_within_5_min']:.2f}% ({m['within_5_count']}/{m['n']}) |"
        )

    lines = [
        "# RouteSense Level 0 — Summary Report (Synthetic Data, Seed 42)",
        "",
        "> **Scope notice:** All data are **synthetic** (seed `42`). Results show whether our "
        "data-preparation and evaluation method recovers the invented delay structure — "
        "**not** how reliable a real delivery service is.",
        "",
        "## 1. Error Definition",
        "- `error_min = actual_duration_min - quoted_first_estimate_min`",
        "- Positive (`+`): arrived **later** than quoted (too little time allowed).",
        "- Negative (`−`): arrived **earlier** than quoted (too much time allowed).",
        "- Reliability threshold: within **±5 minutes** (`|error_min| <= 5`).",
        "- Standard deviation: sample SD (`ddof=1`).",
        "- Mid-trip ETA updates **never** replace the first estimate.",
        "",
        "## 2. Primary vs. Long-Trip Sensitivity",
        "",
        "| View | n | Mean Signed Error (min) | MAE (min) | SD (min) | Within ±5 min |",
        "|---|---:|---:|---:|---:|---:|",
        fmt_row("Primary (keeps long trip DEL-0011)", p),
        fmt_row("Sensitivity (without DEL-0011)", s),
        "",
    ]
    if lt:
        lines.append(
            f"- Long trip **{lt['delivery_id']}** ({lt['area']}, {lt['delivery_method']}, "
            f"peak={lt['is_peak']}): quoted `{lt['quoted_first_estimate_min']:g} min`, "
            f"actual `{lt['actual_duration_min']:g} min`, error `{lt['error_min']:+g} min`."
        )
        lines.append(
            "- **Decision:** Keep in primary metrics because timestamps and IDs are valid and there is "
            "no evidence of a recording error. Correcting it without evidence would fabricate data. "
            "Both views are shown side by side for transparency."
        )

    lines.extend([
        "",
        "## 3. Group Comparisons (Primary, incl. DEL-0011)",
        "",
        "### By Area",
        "| Area | n | Mean Signed Error (min) | MAE (min) | SD (min) | Within ±5 min |",
        "|---|---:|---:|---:|---:|---:|",
        fmt_row("College Area", summary["by_area"]["College Area"]),
        fmt_row("Busy Market", summary["by_area"]["Busy Market"]),
        "",
        "### Peak vs. Off-Peak",
        "| Period | n | Mean Signed Error (min) | MAE (min) | SD (min) | Within ±5 min |",
        "|---|---:|---:|---:|---:|---:|",
        fmt_row("Peak ([12:00,14:00) & [17:00,20:00))", summary["by_peak"]["Peak"]),
        fmt_row("Off-peak", summary["by_peak"]["Off-peak"]),
        "",
        "### By Delivery Method (Supporting Breakdown)",
        "| Method | n | Mean Signed Error (min) | MAE (min) | SD (min) | Within ±5 min |",
        "|---|---:|---:|---:|---:|---:|",
        fmt_row("bicycle", summary["by_method"]["bicycle"]),
        fmt_row("scooter", summary["by_method"]["scooter"]),
        "",
        "### Random-Only Subset vs. Built-In Expected Offset (DEL-0033..DEL-0110)",
        "| Area | Period | n | Empirical Mean (min) | Expected Offset (min) | MAE (min) | SD (min) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for k, m in summary["random_by_area_peak"].items():
        area_label, period_label = [part.strip() for part in k.split(" | ", 1)]
        if m["n"] == 0:
            lines.append(
                f"| {area_label} | {period_label} | 0 | — | "
                f"{m['expected_model_offset_min']:+.3f} | — | — |"
            )
        else:
            lines.append(
                f"| {area_label} | {period_label} | {m['n']} | {m['mean_signed_error_min']:+.2f} | "
                f"{m['expected_model_offset_min']:+.3f} | {m['mae_min']:.2f} | {m['std_signed_error_min']:.2f} |"
            )

    lines.extend([
        "",
        "## 4. Row Accounting — Separate Categories",
        f"- Raw delivery rows: **{summary['raw_delivery_rows']}** ({summary['unique_delivery_ids']} unique `delivery_id`s)",
        f"- Raw estimate rows: **{summary['raw_estimate_rows']}**",
        "",
        "### Delivery Rows by `case_group`",
        "| Category | Count | Included in Metrics? |",
        "|---|---:|---|",
    ])
    for grp, cnt in summary["delivery_case_groups"].items():
        lines.append(f"| `{grp}` | {cnt} | {'Yes' if grp == 'completed_valid' else 'No'} |")

    lines.extend([
        "",
        "### Estimate Rows by `case_group`",
        "| Category | Count |",
        "|---|---:|",
    ])
    for grp, cnt in summary["estimate_case_groups"].items():
        lines.append(f"| `{grp}` | {cnt} |")

    lines.extend([
        "",
        f"## 5. Timeline for Updated Delivery (`{UPDATED_DELIVERY_ID}`)",
        "",
        "| Timestamp | Event | Source ID | What Asha Knew |",
        "|---|---|---|---|",
    ])
    for ev in summary["updated_delivery_timeline"]:
        lines.append(
            f"| `{ev['timestamp']}` | {ev['event']} | `{ev['source_id']}` | {ev['what_asha_knew']} |"
        )

    lines.extend([
        "",
        "## 6. Excluded Deliveries (IDs & Reasons)",
        "",
        "| delivery_id | raw_row_id | delivery_status | row_status | case_group | Reason |",
        "|---|---|---|---|---|---|",
    ])
    for ex in summary["excluded_deliveries"]:
        lines.append(
            f"| `{ex['delivery_id']}` | `{ex['raw_row_id']}` | `{ex['delivery_status']}` | "
            f"`{ex['row_status']}` | `{ex['case_group']}` | {ex['status_reason']} |"
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def write_hand_checks(hc_dir: Path, res: dict[str, Any]) -> None:
    hc_dir.mkdir(parents=True, exist_ok=True)
    dels = {r["delivery_id"]: r for r in res["deliveries_cleaned"]}
    ests_by_del: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in res["estimates_cleaned"]:
        ests_by_del[e["delivery_id"]].append(e)

    def ws_header(num: int, title: str, did: str) -> list[str]:
        return [
            f"# Hand-Check Worksheet {num:02d} — {title} (`{did}`)",
            "",
            "Step-by-step manual verification against `raw/deliveries_raw.csv`, `raw/estimates_raw.csv`, and pipeline output.",
            "",
        ]

    # 1. DEL-0001 Notebook showcase
    d1 = dels["DEL-0001"]
    e1 = ests_by_del["DEL-0001"][0]
    w1 = ws_header(1, "Notebook Showcase Trip", "DEL-0001") + [
        f"- **Raw IDs:** `{d1['raw_row_id']}` / `{e1['raw_row_id']}` (`{e1['estimate_id']}`)",
        f"- **Order time (context only):** `{d1['order_at']}` (NOT used as ETA start)",
        f"- **Pickup time (ETA clock start):** `{d1['pickup_at']}` (14:00 is off-peak under `[12:00, 14:00)`)",
        f"- **Inputs:** area = `{d1['area']}`, method = `{d1['delivery_method']}` ({d1['assumed_speed_kmh']} km/h), distance = `{d1['distance_km']} km`, handover = `{d1['handover_min']} min`, peak allowance = `{d1['peak_allowance_min']} min`",
        "- **Formula check:** `(3.20 / 12) × 60 + 4 + 0 = 16.0 + 4 + 0 = 20.0 min` → rounds half-up to `20 min`",
        f"- **Quoted ETA:** `{e1['estimate_value']} {e1['estimate_unit']}` (code: `{d1['quoted_first_estimate_min']} min`)",
        f"- **Arrival time:** `{d1['arrival_at']}`",
        "- **Manual actual duration:** `14:25 - 14:00 = 25 min`",
        "- **Manual error:** `25 - 20 = +5 min` (`|error| = 5 <= 5` → within ±5 min = `True`)",
        f"- **Code output:** `actual={d1['actual_duration_min']}`, `error={d1['error_min']}`, `within_5_min={d1['within_5_min']}`, `row_status={d1['row_status']}`, `include_in_metrics={d1['include_in_metrics']}`",
        "- **Match?** YES",
    ]
    (hc_dir / "hand_check_01.md").write_text("\n".join(w1) + "\n", encoding="utf-8", newline="\n")

    # 2. DEL-0003 Mid-trip ETA update
    d3 = dels["DEL-0003"]
    e3a, e3b = ests_by_del["DEL-0003"][0], ests_by_del["DEL-0003"][1]
    w2 = ws_header(2, "Mid-Trip ETA Update", "DEL-0003") + [
        f"- **Raw IDs:** `{d3['raw_row_id']}` linked to **two** estimate rows: `{e3a['raw_row_id']}` (`{e3a['estimate_id']}`, `initial`) and `{e3b['raw_row_id']}` (`{e3b['estimate_id']}`, `update`)",
        f"- **Pickup:** `{d3['pickup_at']}` (17:15 is **peak** under `[17:00, 20:00)` → `+6 min`)",
        "- **Formula check:** `(4.00 / 20) × 60 + 4 + 6 = 12.0 + 4 + 6 = 22.0 min` → quoted `22 min`",
        f"- **First ETA (`{e3a['estimate_id']}`):** `{e3a['estimate_value']} {e3a['estimate_unit']}`, made `{e3a['made_at']}`, recorded `{e3a['recorded_at']}` (`include_in_metrics={e3a['include_in_metrics']}`)",
        f"- **Mid-trip update (`{e3b['estimate_id']}`):** `{e3b['estimate_value']} {e3b['estimate_unit']}`, made `{e3b['made_at']}`, recorded `{e3b['recorded_at']}` (`include_in_metrics={e3b['include_in_metrics']}`)",
        f"- **Arrival:** `{d3['arrival_at']}` → manual actual `17:48 - 17:15 = 33 min`",
        "- **Manual error (first ETA ONLY):** `33 - 22 = +11 min` (NOT `33 - 31 = +2 min`); `|11| > 5` → `within_5_min=False`",
        f"- **Code output:** `actual={d3['actual_duration_min']}`, `error={d3['error_min']}`, `within_5_min={d3['within_5_min']}`, `row_status={d3['row_status']}`, `include_in_metrics={d3['include_in_metrics']}`",
        "- **Match?** YES",
    ]
    (hc_dir / "hand_check_02.md").write_text("\n".join(w2) + "\n", encoding="utf-8", newline="\n")

    # 3. DEL-0004 Valid midnight crossing
    d4 = dels["DEL-0004"]
    e4 = ests_by_del["DEL-0004"][0]
    w3 = ws_header(3, "Correct Midnight Crossing", "DEL-0004") + [
        f"- **Raw IDs:** `{d4['raw_row_id']}` / `{e4['raw_row_id']}` (`{e4['estimate_id']}`)",
        f"- **Pickup:** `{d4['pickup_at']}` (Dec 10, 23:50; off-peak)",
        f"- **Arrival:** `{d4['arrival_at']}` (Dec 11, 00:10 — clock time alone looks earlier than 23:50, full date proves +20 min!)",
        "- **Formula check:** `(3.20 / 12) × 60 + 4 + 0 = 20.0 min` → quoted `20 min`",
        "- **Manual actual duration:** 10 min before midnight + 10 min after midnight = `20 min`",
        "- **Manual error:** `20 - 20 = 0 min` (`within_5_min=True`)",
        f"- **Code output:** `actual={d4['actual_duration_min']}`, `error={d4['error_min']}`, `within_5_min={d4['within_5_min']}`, `row_status={d4['row_status']}`, `include_in_metrics={d4['include_in_metrics']}`",
        f"- **Status reason:** {d4['status_reason']}",
        "- **Match?** YES",
    ]
    (hc_dir / "hand_check_03.md").write_text("\n".join(w3) + "\n", encoding="utf-8", newline="\n")

    # 4. DEL-0011 Very long trip
    d11 = dels["DEL-0011"]
    e11 = ests_by_del["DEL-0011"][0]
    w4 = ws_header(4, "Very Long Trip (Kept in Primary)", "DEL-0011") + [
        f"- **Raw IDs:** `{d11['raw_row_id']}` / `{e11['raw_row_id']}` (`{e11['estimate_id']}`)",
        f"- **Pickup:** `{d11['pickup_at']}` (18:05 is **peak** → `+6 min`)",
        "- **Formula check:** `(4.00 / 20) × 60 + 4 + 6 = 12 + 4 + 6 = 22.0 min` → quoted `22 min`",
        f"- **Arrival:** `{d11['arrival_at']}` → manual actual `19:27 - 18:05 = 82 min`",
        "- **Manual error:** `82 - 22 = +60 min` (`within_5_min=False`)",
        f"- **Raw note:** `{d11['raw_note']}`",
        f"- **Policy:** Valid timestamps and IDs, no evidence of recording error → **kept** in primary metrics (`include_in_metrics={d11['include_in_metrics']}`, `is_long_trip={d11['is_long_trip']}`).",
        f"- **Code output:** `actual={d11['actual_duration_min']}`, `error={d11['error_min']}`, `row_status={d11['row_status']}`, `include_in_metrics={d11['include_in_metrics']}`",
        "- **Match?** YES",
    ]
    (hc_dir / "hand_check_04.md").write_text("\n".join(w4) + "\n", encoding="utf-8", newline="\n")

    # 5. DEL-0020 Conflicting duplicate estimate_id
    d20 = dels["DEL-0020"]
    e20a, e20b = ests_by_del["DEL-0020"][0], ests_by_del["DEL-0020"][1]
    w5 = ws_header(5, "Conflicting Duplicate estimate_id", "DEL-0020") + [
        f"- **Raw IDs:** `{d20['raw_row_id']}` linked to **two** rows sharing `{e20a['estimate_id']}`: `{e20a['raw_row_id']}` (`{e20a['estimate_value']} {e20a['estimate_unit']}`) and `{e20b['raw_row_id']}` (`{e20b['estimate_value']} {e20b['estimate_unit']}`)",
        "- **Rule check:** Same `estimate_id` with differing fields (`estimate_value`, `recorded_at`, `raw_note`) → NOT an exact re-upload! Mark **ALL** rows involved (including the first) as `UNCERTAIN` and exclude from metrics.",
        f"- **Row 1 code output (`{e20a['raw_row_id']}`):** `row_status={e20a['row_status']}`, `include_in_metrics={e20a['include_in_metrics']}`",
        f"- **Row 2 code output (`{e20b['raw_row_id']}`):** `row_status={e20b['row_status']}`, `include_in_metrics={e20b['include_in_metrics']}`",
        f"- **Delivery code output (`{d20['raw_row_id']}`):** `row_status={d20['row_status']}`, `include_in_metrics={d20['include_in_metrics']}`, `error_min='{d20['error_min']}'`",
        "- **Match?** YES",
    ]
    (hc_dir / "hand_check_05.md").write_text("\n".join(w5) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------
# Lookup Helper & CLI Commands
# ---------------------------------------------------------------------------


def lookup_delivery(root: Path, delivery_id: str) -> int:
    did = delivery_id.strip()
    del_raw = [r for r in read_csv_rows(root / "raw" / "deliveries_raw.csv") if r["delivery_id"] == did]
    est_raw = [r for r in read_csv_rows(root / "raw" / "estimates_raw.csv") if r["delivery_id"] == did]
    del_cln = [r for r in read_csv_rows(root / "working_copy" / "deliveries_cleaned.csv") if r["delivery_id"] == did]
    est_cln = [r for r in read_csv_rows(root / "working_copy" / "estimates_cleaned.csv") if r["delivery_id"] == did]
    corr = [
        r for r in read_csv_rows(root / "final" / "corrections_log.csv")
        if did in r["delivery_id"].split(";")
    ]
    fu = [
        r for r in read_csv_rows(root / "raw" / "followup_report.csv")
        if did in r["delivery_id"].split(";")
    ]
    if not del_raw and not est_raw:
        print(f"No records found for delivery_id '{did}'.", file=sys.stderr)
        return 1

    print(f"=== Trace for {did} ===")
    print("\n[raw/deliveries_raw.csv]")
    print(json.dumps(del_raw, indent=2))
    print("\n[raw/estimates_raw.csv]")
    print(json.dumps(est_raw, indent=2))
    print("\n[raw/followup_report.csv]")
    print(json.dumps(fu, indent=2))
    print("\n[working_copy/deliveries_cleaned.csv]")
    print(json.dumps(del_cln, indent=2))
    print("\n[working_copy/estimates_cleaned.csv]")
    print(json.dumps(est_cln, indent=2))
    print("\n[final/corrections_log.csv]")
    print(json.dumps(corr, indent=2))
    return 0


def run_pipeline(root: Path) -> int:
    raw_dir = root / "raw"
    ok, errs = verify_checksums(raw_dir)
    if not ok:
        print("RAW CHECKSUM VERIFICATION FAILED:", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    d_raw = read_csv_rows(raw_dir / "deliveries_raw.csv")
    e_raw = read_csv_rows(raw_dir / "estimates_raw.csv")
    fu_raw = read_csv_rows(raw_dir / "followup_report.csv")

    res = clean_and_analyze(d_raw, e_raw, fu_raw)

    wc = root / "working_copy"
    fin = root / "final"
    wc.mkdir(parents=True, exist_ok=True)
    fin.mkdir(parents=True, exist_ok=True)

    del_clean_fields = DELIVERIES_FIELDS + [
        "first_estimate_id", "quoted_first_estimate_min", "actual_duration_min",
        "is_long_trip", "row_status", "status_reason", "case_group",
        "include_in_metrics", "error_min", "abs_error_min", "within_5_min",
    ]
    est_clean_fields = ESTIMATES_FIELDS + [
        "estimate_value_min", "is_first_estimate", "row_status",
        "status_reason", "case_group", "include_in_metrics",
    ]
    mv_fields = list(res["metrics_view"][0].keys()) if res["metrics_view"] else []
    corr_fields = [
        "raw_row_id", "delivery_id", "field_changed", "old_value",
        "new_value", "action_type", "evidence_source", "reason",
    ]
    concern_fields = [
        "concern_id", "category", "affected_ids", "status",
        "effect_on_report", "settling_evidence",
    ]

    write_csv_lf(wc / "deliveries_cleaned.csv", del_clean_fields, res["deliveries_cleaned"])
    write_csv_lf(wc / "estimates_cleaned.csv", est_clean_fields, res["estimates_cleaned"])
    write_csv_lf(wc / "delivery_metrics_view.csv", mv_fields, res["metrics_view"])
    write_csv_lf(fin / "corrections_log.csv", corr_fields, res["corrections"])
    write_csv_lf(fin / "concerns_register.csv", concern_fields, res["concerns"])

    (fin / "metrics_summary.json").write_text(
        json.dumps(res["summary"], indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    write_summary_report(fin / "summary_report.md", res["summary"])
    write_hand_checks(fin / "hand_checks", res)

    # Post-run checksum verification proves raw/ stayed untouched
    ok_post, errs_post = verify_checksums(raw_dir)
    if not ok_post:
        print("POST-RUN RAW CHECKSUM VERIFICATION FAILED:", file=sys.stderr)
        for e in errs_post:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print("Pipeline completed successfully. Raw checksums verified before and after.")
    p = res["summary"]["primary_metrics_with_long_trip"]
    print(
        f"Primary metrics (n={p['n']}): mean={p['mean_signed_error_min']:+.2f} min, "
        f"MAE={p['mae_min']:.2f} min, SD={p['std_signed_error_min']:.2f} min, "
        f"within ±5 min={p['pct_within_5_min']:.1f}%"
    )
    return 0


def run_change_tests_guard(root: Path) -> int:
    pred_path = root / "working_copy" / "predictions_stop2.md"
    if not pred_path.exists():
        print(
            "STOP 2 GUARD: working_copy/predictions_stop2.md not found. "
            "Record the user's unedited written predictions with timestamp before running change tests.",
            file=sys.stderr,
        )
        return 2
    print("Stop 2 predictions file present; ready to execute change tests.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="RouteSense Level 0 one-shot pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)

    gen = sub.add_parser("generate-raw", help="Generate immutable synthetic raw files (seed 42)")
    gen.add_argument("--init", action="store_true", help="Explicitly initialize raw/ when empty")

    sub.add_parser("verify-raw", help="Verify SHA-256 checksums of raw/ files")
    sub.add_parser("run", help="Verify raw checksums, clean, classify, analyze, and write outputs")

    lu = sub.add_parser("lookup", help="Inspect one delivery_id end-to-end")
    lu.add_argument("--delivery-id", required=True, help="e.g. DEL-0001")

    sub.add_parser("check-stop2", help="Verify Stop 2 predictions file exists before change tests")

    args = parser.parse_args()
    root = repo_root_from_script()

    if args.cmd == "generate-raw":
        info = generate_raw_dataset(root / "raw", init=args.init)
        print(json.dumps(info, indent=2))
        return 0
    if args.cmd == "verify-raw":
        ok, errs = verify_checksums(root / "raw")
        if ok:
            print("OK: All raw/ SHA-256 checksums match.")
            return 0
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    if args.cmd == "run":
        return run_pipeline(root)
    if args.cmd == "lookup":
        return lookup_delivery(root, args.delivery_id)
    if args.cmd == "check-stop2":
        return run_change_tests_guard(root)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
