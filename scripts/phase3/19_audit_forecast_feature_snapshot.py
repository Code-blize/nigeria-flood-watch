#!/usr/bin/env python3
"""Audit NigeriaFloodWatch Phase 3 Task 8 feature snapshot outputs.

Run from the repository root:
    python scripts/phase3/19_audit_forecast_feature_snapshot.py

This audit is intentionally specific to the strict hypothetical 2018 snapshot
created by 18_engineer_forecast_aligned_features.py. It verifies row identity,
static missingness, dynamic withholding, lineage, report metadata and CSV/GPKG
consistency. It does not certify that the historical target labels are fit-ready.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT_MARKERS = ("data", "docs", "scripts")
STATIC_FEATURES = [
    "elevation_mean_m",
    "elevation_min_m",
    "slope_mean_deg",
    "aspect_sin_mean",
    "aspect_cos_mean",
    "aspect_circular_mean_deg",
    "aspect_resultant_length",
]
DYNAMIC_FEATURES = [
    "rain_1d_mm",
    "rain_3d_mm",
    "rain_7d_mm",
    "rain_14d_mm",
    "glofas_discharge_forecast_t72h_ensemble_mean_m3s",
]
EXPECTED_ROWS = 320_626
EXPECTED_STATIC_MISSING = {
    "elevation_mean_m": 0,
    "elevation_min_m": 0,
    "slope_mean_deg": 0,
    "aspect_sin_mean": 3_953,
    "aspect_cos_mean": 3_953,
    "aspect_circular_mean_deg": 3_954,
    "aspect_resultant_length": 3_953,
}
EXPECTED_CUTOFF = "2018-09-17T05:25:00+00:00"


def find_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in (here.parent, *here.parents):
        if all((candidate / marker).is_dir() for marker in ROOT_MARKERS):
            return candidate
    raise RuntimeError("Could not find repository root containing data/, docs/, scripts/.")


def parse_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp lacks UTC offset: {value}")
    return dt.astimezone(timezone.utc)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    root = find_root()
    ml = root / "data/processed/ml"
    csv_path = ml / "forecast_feature_table.csv"
    gpkg_path = ml / "forecast_feature_table.gpkg"
    lineage_path = ml / "feature_value_lineage.csv"
    report_path = ml / "forecast_feature_generation_report.json"

    for path in (csv_path, gpkg_path, lineage_path, report_path):
        require(path.is_file(), f"Missing Task 8 output: {path.relative_to(root)}")

    print(f"Repository root: {root}")
    print("Reading CSV, lineage and generation report...")
    table = pd.read_csv(csv_path, low_memory=False)
    lineage = pd.read_csv(lineage_path, keep_default_na=False, low_memory=False)
    report = json.loads(report_path.read_text(encoding="utf-8"))

    # Row identity and feature schema.
    require(len(table) == EXPECTED_ROWS, f"Expected {EXPECTED_ROWS:,} rows; found {len(table):,}.")
    require("cell_id" in table.columns, "CSV has no cell_id column.")
    require(table["cell_id"].notna().all(), "CSV contains null cell_id values.")
    require(table["cell_id"].is_unique, "CSV contains duplicate cell_id values.")
    required_features = STATIC_FEATURES + DYNAMIC_FEATURES
    missing_cols = sorted(set(required_features) - set(table.columns))
    require(not missing_cols, f"Feature columns missing from CSV: {missing_cols}")

    print("\nSTATIC MISSINGNESS")
    observed_missing = {}
    for feature in STATIC_FEATURES:
        observed_missing[feature] = int(table[feature].isna().sum())
        print(f"{feature}: {observed_missing[feature]:,}")
    require(observed_missing == EXPECTED_STATIC_MISSING,
            f"Static missingness changed. Expected {EXPECTED_STATIC_MISSING}, got {observed_missing}.")

    print("\nDYNAMIC FEATURE ELIGIBILITY")
    dynamic_valid = {}
    for feature in DYNAMIC_FEATURES:
        dynamic_valid[feature] = int(table[feature].notna().sum())
        print(f"{feature}: {dynamic_valid[feature]:,} valid values")
    require(all(n == 0 for n in dynamic_valid.values()),
            f"This strict 2018 snapshot unexpectedly contains dynamic values: {dynamic_valid}")
    require((table["dynamic_features_status"] == "NO_DYNAMIC_FEATURES_ELIGIBLE_FOR_2018_ISSUE").all(),
            "Unexpected dynamic_features_status value.")
    included = table["dynamic_features_included"].fillna("").astype(str).str.strip()
    require((included == "").all(), "Dynamic feature inclusion field is not empty for all rows.")

    # Enforce issue/cutoff/target horizon metadata.
    require(table["prediction_time_utc"].nunique() == 1, "CSV contains more than one prediction time.")
    require(table["feature_cutoff_time_utc"].nunique() == 1, "CSV contains more than one feature cutoff.")
    require(table["target_valid_time_utc"].nunique() == 1, "CSV contains more than one target valid time.")
    cutoff = parse_utc(table["feature_cutoff_time_utc"].iloc[0])
    prediction = parse_utc(table["prediction_time_utc"].iloc[0])
    target = parse_utc(table["target_valid_time_utc"].iloc[0])
    require(cutoff.isoformat() == EXPECTED_CUTOFF, f"Unexpected cutoff: {cutoff.isoformat()}")
    require(cutoff == prediction, "Prediction time and feature cutoff differ.")
    require((target - prediction).total_seconds() == 72 * 3600, "Target valid time is not exactly 72 hours after issue time.")

    # Report consistency.
    qa = report.get("qa", {})
    require(qa.get("output_rows") == EXPECTED_ROWS, "Generation report row count mismatch.")
    require(qa.get("unique_cell_ids") == EXPECTED_ROWS, "Generation report unique cell count mismatch.")
    require(qa.get("duplicate_cell_ids") == 0, "Generation report reports duplicate cell IDs.")
    require(qa.get("all_grid_cells_matched_static") is True, "Generation report says static join was incomplete.")
    require(qa.get("no_imputation_performed") is True, "Generation report does not confirm no imputation.")
    require(qa.get("temporal_cutoff_enforced") is True, "Generation report does not confirm cutoff enforcement.")
    require(report.get("dynamic_features", {}).get("included", []) == [], "Report lists a dynamic feature as included.")
    require(report.get("static_features", {}).get("included") == STATIC_FEATURES,
            "Report static feature list does not match expected predictors.")

    # Lineage coverage for all included static features and all withheld candidates.
    require("record_type" in lineage.columns and "feature_name" in lineage.columns,
            "Lineage file is missing key fields.")
    static_records = lineage.loc[lineage["record_type"] == "static_cell_id_keyed_source_table"]
    static_lineage_features = set(static_records["feature_name"].astype(str))
    require(static_lineage_features == set(STATIC_FEATURES),
            f"Static lineage feature coverage mismatch: {static_lineage_features}")
    for _, row in static_records.iterrows():
        available = parse_utc(row["available_at_utc"])
        require(available <= cutoff, f"Static feature {row['feature_name']} is available after cutoff.")

    exclusion_records = lineage.loc[lineage["record_type"] == "feature_level_temporal_exclusion"]
    excluded_names = set(exclusion_records["feature_name"].astype(str))
    expected_excluded = set(DYNAMIC_FEATURES) | {"glofas_historical_discharge_m3s", "glofas_discharge_reforecast_t72h_ensemble_mean_m3s", "distance_to_hydrorivers_channel_m"}
    require(expected_excluded.issubset(excluded_names),
            f"Expected withheld features missing from lineage: {sorted(expected_excluded - excluded_names)}")
    require(exclusion_records["value_status"].astype(str).str.startswith("WITHHELD").all(),
            "A temporal exclusion lineage row is not marked WITHHELD.")

    print("\nGEOPACKAGE CHECK")
    gpkg = gpd.read_file(gpkg_path, layer="forecast_features")
    require(len(gpkg) == EXPECTED_ROWS, f"GeoPackage has {len(gpkg):,} rows.")
    require(gpkg.crs is not None and gpkg.crs.to_epsg() == 32632,
            f"GeoPackage CRS is not EPSG:32632: {gpkg.crs}")
    require(gpkg["cell_id"].notna().all() and gpkg["cell_id"].is_unique,
            "GeoPackage cell_id values are null or duplicated.")
    require(gpkg.geometry.notna().all() and (~gpkg.geometry.is_empty).all(),
            "GeoPackage contains null or empty geometries.")

    # Compare key and predictor values between CSV and GeoPackage, by cell_id.
    compare_cols = ["cell_id", *STATIC_FEATURES, *DYNAMIC_FEATURES]
    csv_cmp = table[compare_cols].sort_values("cell_id").reset_index(drop=True)
    gpkg_cmp = pd.DataFrame(gpkg[compare_cols]).sort_values("cell_id").reset_index(drop=True)
    require(csv_cmp["cell_id"].equals(gpkg_cmp["cell_id"]), "CSV and GeoPackage cell IDs differ.")
    for feature in STATIC_FEATURES + DYNAMIC_FEATURES:
        a = pd.to_numeric(csv_cmp[feature], errors="coerce").to_numpy(dtype=float)
        b = pd.to_numeric(gpkg_cmp[feature], errors="coerce").to_numpy(dtype=float)
        require(np.allclose(a, b, rtol=0, atol=1e-9, equal_nan=True),
                f"CSV and GeoPackage values differ for {feature}.")

    print(f"GeoPackage rows: {len(gpkg):,}")
    print(f"GeoPackage CRS: {gpkg.crs}")
    print(f"Lineage records: {len(lineage):,}")
    print(f"Static lineage records: {len(static_records)}")
    print(f"Feature-level exclusion records: {len(exclusion_records)}")
    print("CSV/GeoPackage predictor values: MATCH")
    print("Temporal cutoff and 72-hour horizon: PASS")
    print("No-imputation and missingness preservation: PASS")
    print("\nTASK 8 SNAPSHOT AUDIT: PASS")
    print("Note: this validates feature snapshot integrity, not target-label completeness or binary training readiness.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"TASK 8 SNAPSHOT AUDIT: FAIL — {exc}", file=sys.stderr)
        raise
