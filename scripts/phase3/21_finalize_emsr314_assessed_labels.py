#!/usr/bin/env python3
"""Finalize the 2018 EMSR314 single-snapshot labels using the audited mask.

Run from the NigeriaFloodWatch repository root:
    python scripts/phase3/21_finalize_emsr314_assessed_labels.py

This is the next data-integration step after script 18's geometry audit. It:
  * verifies the audit JSON and geometry checks;
  * joins the cell-level mask audit to the existing Task 7 label audit;
  * promotes >=10% mapped-flood-overlap cells to CONFIRMED_POSITIVE;
  * promotes >=90% assessed-mask coverage with zero flood overlap to
    ASSESSED_NOT_FLOODED;
  * retains every other cell as UNKNOWN;
  * rebuilds the labelled training-sample CSV and GeoPackage with both classes;
  * updates the Task 7 sample-construction report with the single-event scope.

Important scope:
  The target observation is 2018-09-20 05:25 UTC. The associated issue time,
  2018-09-17 05:25 UTC, remains hypothetical/back-calculated. These labels
  support a single-event retrospective spatial benchmark only. They do not
  establish an operational forecast or unseen-event generalisation.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT_MARKERS = ("data", "docs", "scripts")
ROOT = next(
    (p for p in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents)
     if all((p / marker).is_dir() for marker in ROOT_MARKERS)),
    None,
)
if ROOT is None:
    raise RuntimeError("Could not identify repository root (expected data/, docs/ and scripts/).")

ML = ROOT / "data/processed/ml"
REPORTS = ROOT / "reports/phase4"
PATHS = {
    "mask_json": ML / "emsr314_2018_assessed_mask_audit.json",
    "mask_csv": REPORTS / "emsr314_2018_assessed_mask_cell_audit.csv",
    "label_audit": ML / "sample_label_audit.csv",
    "static_features": ML / "features/static/static_grid_features.csv",
    "grid": ML / "candidate_grids/grid_100m.gpkg",
    "target_audit": ML / "target_feasibility_audit.json",
    "sample_report": ML / "sample_construction_report.json",
}
OUTPUTS = {
    "label_audit": ML / "sample_label_audit.csv",
    "training_samples_csv": ML / "training_samples.csv",
    "training_samples_gpkg": ML / "training_samples.gpkg",
    "sample_report": ML / "sample_construction_report.json",
}

CRS = "EPSG:32632"
POSITIVE_THRESHOLD_PCT = 10.0
NEGATIVE_COVERAGE_THRESHOLD_PCT = 90.0
ZERO_OVERLAP_TOLERANCE_PCT = 1e-9
EXPECTED_STATUS = "GEOMETRY_AUDIT_PASS_CANDIDATE_MASK_READY_FOR_REVIEW"
EXPECTED_EVENT_ID = "LOKOJA_FLOOD_2018"
EXPECTED_OBSERVATION_TIME = "2018-09-20T05:25:00+00:00"
EXPECTED_HYPOTHETICAL_ISSUE_TIME = "2018-09-17T05:25:00+00:00"
STATIC_FEATURES = [
    "elevation_mean_m",
    "elevation_min_m",
    "slope_mean_deg",
    "aspect_sin_mean",
    "aspect_cos_mean",
    "aspect_circular_mean_deg",
    "aspect_resultant_length",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path.relative_to(ROOT)}")
    return value


def atomic_csv(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        frame.to_csv(temp, index=False)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def atomic_json(value: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temp.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def main() -> int:
    missing = [str(p.relative_to(ROOT)) for p in PATHS.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required input(s) missing; no outputs changed:\n- " + "\n- ".join(missing))

    mask_report = read_json(PATHS["mask_json"])
    if mask_report.get("status") != EXPECTED_STATUS:
        raise ValueError(
            "Assessed-mask geometry audit is not in the expected pass-candidate state: "
            f"{mask_report.get('status')!r}. No outputs changed."
        )
    checks = mask_report.get("geometry_checks", {})
    if not checks or not all(value is True for value in checks.values()):
        raise ValueError(f"Not all assessed-mask geometry checks passed: {checks}. No outputs changed.")
    if mask_report.get("event_id") != EXPECTED_EVENT_ID:
        raise ValueError("Assessed-mask event_id does not match the 2018 Lokoja event.")
    if mask_report.get("target_observation_time_utc") != EXPECTED_OBSERVATION_TIME:
        raise ValueError("Assessed-mask observation time differs from the frozen target observation.")
    if mask_report.get("hypothetical_prediction_time_utc") != EXPECTED_HYPOTHETICAL_ISSUE_TIME:
        raise ValueError("Assessed-mask hypothetical issue time differs from the current target schedule.")
    if float(mask_report.get("flood_area_outside_assessed_mask_pct", 100.0)) > 0.50:
        raise ValueError("Mapped flood extent falls materially outside the assessed mask (>0.5%).")

    target_report = read_json(PATHS["target_audit"])
    target_2018 = target_report.get("2018", {})
    if target_2018.get("observation_time_utc") != EXPECTED_OBSERVATION_TIME:
        raise ValueError("Target feasibility audit observation time does not match mask audit.")
    if target_2018.get("hypothetical_issue_time_utc") != EXPECTED_HYPOTHETICAL_ISSUE_TIME:
        raise ValueError("Target feasibility audit issue time does not match mask audit.")

    mask = pd.read_csv(PATHS["mask_csv"], dtype={"cell_id": "string"}, low_memory=False)
    required_mask = {"cell_id", "assessed_coverage_pct", "flood_overlap_pct", "positive_candidate_10pct", "negative_candidate_90pct"}
    if not required_mask.issubset(mask.columns):
        raise ValueError("Mask CSV lacks required fields: " + ", ".join(sorted(required_mask - set(mask.columns))))
    if mask["cell_id"].isna().any() or mask["cell_id"].duplicated().any():
        raise ValueError("Mask CSV contains missing or duplicate cell_id values.")

    expected_positive = int(mask_report.get("positive_candidates_10pct", -1))
    expected_negative = int(mask_report.get("assessed_not_flooded_candidates_90pct", -1))
    if expected_positive < 1 or expected_negative < 1:
        raise ValueError("Mask audit does not contain both positive and assessed-not-flooded candidates.")
    positive_mask = pd.to_numeric(mask["flood_overlap_pct"], errors="coerce").ge(POSITIVE_THRESHOLD_PCT)
    coverage = pd.to_numeric(mask["assessed_coverage_pct"], errors="coerce")
    overlap = pd.to_numeric(mask["flood_overlap_pct"], errors="coerce")
    negative_mask = coverage.ge(NEGATIVE_COVERAGE_THRESHOLD_PCT) & overlap.le(ZERO_OVERLAP_TOLERANCE_PCT)
    if int(positive_mask.sum()) != expected_positive:
        raise ValueError("Positive count recomputed from mask CSV disagrees with mask JSON.")
    if int(negative_mask.sum()) != expected_negative:
        raise ValueError("Negative count recomputed from mask CSV disagrees with mask JSON.")
    if (positive_mask & negative_mask).any():
        raise ValueError("Positive and assessed-not-flooded candidate rules overlap.")

    labels = pd.read_csv(PATHS["label_audit"], dtype={"cell_id": "string", "sample_id": "string"}, low_memory=False)
    required_labels = {"sample_id", "cell_id", "row", "col", "event_id", "prediction_time", "feature_cutoff_time"}
    if not required_labels.issubset(labels.columns):
        raise ValueError("Existing Task 7 label audit lacks required fields: " + ", ".join(sorted(required_labels - set(labels.columns))))
    if labels["cell_id"].isna().any() or labels["cell_id"].duplicated().any():
        raise ValueError("Existing Task 7 label audit contains missing or duplicate cell IDs.")

    # The mask audit covers the full candidate grid; the existing Task 7 audit
    # has one known unmatched feature/grid cell. Only the label-audit population
    # is retained here, and every one of its IDs must resolve in the mask audit.
    label_cell_ids = set(labels["cell_id"].astype(str))
    mask_cell_ids = set(mask["cell_id"].astype(str))
    missing_mask_ids = sorted(label_cell_ids - mask_cell_ids)
    if missing_mask_ids:
        raise ValueError(f"{len(missing_mask_ids):,} Task 7 label cells are absent from the mask audit; no outputs changed.")
    mask_only_ids = sorted(mask_cell_ids - label_cell_ids)
    mask_only = mask.loc[mask["cell_id"].astype(str).isin(mask_only_ids)]
    mask_only_positive = int(pd.to_numeric(mask_only["flood_overlap_pct"], errors="coerce").ge(POSITIVE_THRESHOLD_PCT).sum())
    mask_only_negative = int((
        pd.to_numeric(mask_only["assessed_coverage_pct"], errors="coerce").ge(NEGATIVE_COVERAGE_THRESHOLD_PCT)
        & pd.to_numeric(mask_only["flood_overlap_pct"], errors="coerce").le(ZERO_OVERLAP_TOLERANCE_PCT)
    ).sum())
    mask_cols = ["assessed_coverage_pct", "flood_overlap_pct", "positive_candidate_10pct", "negative_candidate_90pct"]
    labels = labels.drop(columns=[c for c in mask_cols if c in labels.columns], errors="ignore")
    labels = labels.merge(mask[["cell_id", *mask_cols]], on="cell_id", how="left", validate="one_to_one")

    positive = pd.to_numeric(labels["flood_overlap_pct"], errors="coerce").ge(POSITIVE_THRESHOLD_PCT)
    negative = (
        pd.to_numeric(labels["assessed_coverage_pct"], errors="coerce").ge(NEGATIVE_COVERAGE_THRESHOLD_PCT)
        & pd.to_numeric(labels["flood_overlap_pct"], errors="coerce").le(ZERO_OVERLAP_TOLERANCE_PCT)
    )
    if (positive & negative).any():
        raise ValueError("Joined label rules unexpectedly overlap.")

    labels["target_flood_72h"] = np.select([positive, negative], [1, 0], default=np.nan)
    labels["target_label_status"] = np.select(
        [positive, negative],
        ["CONFIRMED_POSITIVE", "ASSESSED_NOT_FLOODED"],
        default="UNKNOWN_NOT_ASSESSED_OR_AMBIGUOUS",
    )
    labels["target_label_reason"] = np.select(
        [positive, negative],
        [
            "COSMO-SkyMed observed flood polygon overlap >=10% of cell at the target observation time; all 1,509 flood polygons verified as source ID 2.",
            "At least 90% of cell area lies within the COSMO-SkyMed image footprint inside the EMSR314 AOI and outside the explicit Not Analysed area; zero mapped flood overlap.",
        ],
        default="Insufficient assessed coverage, nonzero flood overlap below the positive threshold, or otherwise ambiguous; retained as unknown.",
    )
    labels["negative_label_status"] = np.where(negative, "ASSESSED_NOT_FLOODED", "NOT_ASSIGNED")
    labels["target_confidence"] = np.where(positive | negative, "moderate", "unknown")
    labels["target_source_id"] = "EMSR314_observed_event_a|dmg_src_id=2|COSMO-SkyMed"
    labels["label_method_version"] = "EMSR314_COSMO_SkyMed_assessed_mask_10pct_positive_90pct_negative_v2"
    labels["target_observation_time_utc"] = EXPECTED_OBSERVATION_TIME
    labels["prediction_time_status"] = "HYPOTHETICAL_BACK_CALCULATED_NOT_AN_OBSERVED_OPERATIONAL_ISSUE_TIME"
    labels["mask_audit_status"] = mask_report["status"]
    labels["mask_audit_json_path"] = str(PATHS["mask_json"].relative_to(ROOT))
    labels["mask_audit_cell_coverage_pct"] = pd.to_numeric(labels["assessed_coverage_pct"], errors="coerce")
    labels["binary_supervised_fit_eligible"] = positive | negative
    labels["operational_72h_forecast_eligible"] = False

    positive_count = int(positive.sum())
    negative_count = int(negative.sum())
    unknown_count = int((~(positive | negative)).sum())
    if positive_count + mask_only_positive != expected_positive or negative_count + mask_only_negative != expected_negative:
        raise ValueError(
            "Label/mask counts do not reconcile after excluding mask-only cell IDs: "
            f"labels positive/negative={positive_count}/{negative_count}; "
            f"mask-only positive/negative={mask_only_positive}/{mask_only_negative}; "
            f"mask totals={expected_positive}/{expected_negative}."
        )
    if positive_count < 1 or negative_count < 1:
        raise ValueError("Both target classes are required for a spatial benchmark.")

    # Build the modelling sample export from all and only the known labels.
    static = pd.read_csv(PATHS["static_features"], dtype={"cell_id": "string"}, low_memory=False)
    required_static = {"cell_id", *STATIC_FEATURES, "distance_to_hydrorivers_channel_m"}
    if not required_static.issubset(static.columns):
        raise ValueError("Static feature table lacks required fields: " + ", ".join(sorted(required_static - set(static.columns))))
    if static["cell_id"].isna().any() or static["cell_id"].duplicated().any():
        raise ValueError("Static feature table contains missing or duplicate cell IDs.")

    known = labels.loc[positive | negative].copy()
    known = known.merge(static[["cell_id", *STATIC_FEATURES, "distance_to_hydrorivers_channel_m"]], on="cell_id", how="left", validate="one_to_one", indicator=True)
    if not known["_merge"].eq("both").all():
        missing = int((known["_merge"] != "both").sum())
        raise ValueError(f"{missing:,} labelled cells have no static feature row.")
    known = known.drop(columns="_merge")
    known["target_flood_72h"] = known["target_flood_72h"].astype("int8")
    known["target_window_type"] = "single_valid_instant_not_interval"
    known["target_source_observation_time_utc"] = EXPECTED_OBSERVATION_TIME
    known["target_confidence_reason"] = np.where(
        known["target_flood_72h"].eq(1),
        "Moderate: mapped COSMO-SkyMed flood polygon with verified source link; mapped-extent confidence remains moderate.",
        "Moderate: cell meets the assessed-mask coverage rule and has zero mapped flood overlap; assessment is limited to the EMSR314 single acquisition snapshot.",
    )
    known["sample_table_status"] = "SINGLE_EVENT_RETROSPECTIVE_SPATIAL_BENCHMARK_ONLY_NOT_EVENT_HELD_OUT_OR_OPERATIONAL_FORECAST"
    known["binary_supervised_fit_eligible"] = True
    known["operational_72h_forecast_eligible"] = False
    known["dynamic_predictor_snapshot_id"] = "NONE_ELIGIBLE_FOR_2018_ISSUE"
    known["dynamic_predictor_count"] = 0
    static_missing = known[STATIC_FEATURES].isna()
    known["predictor_missing_count"] = static_missing.sum(axis=1).astype(int)
    known["predictor_missing_names"] = [";".join(STATIC_FEATURES[j] for j, missing in enumerate(row) if missing) for row in static_missing.to_numpy()]
    known["feature_snapshot_sha256"] = sha256(PATHS["static_features"])
    known["feature_snapshot_id"] = "SRTM_STATIC_" + known["feature_snapshot_sha256"].iloc[0][:16]
    known["static_feature_available_at_utc"] = "2014-11-20T23:59:59+00:00"
    # HydroRIVERS distance is retained only as audit context and is not an input predictor.
    known = known.drop(columns="distance_to_hydrorivers_channel_m")

    # Check key and label invariants before any write.
    if known["sample_id"].duplicated().any():
        raise ValueError("Known-label training export contains duplicate sample IDs.")
    if set(known["target_flood_72h"].unique()) != {0, 1}:
        raise ValueError("Known-label training export must contain both classes.")
    if not known["target_label_status"].isin(["CONFIRMED_POSITIVE", "ASSESSED_NOT_FLOODED"]).all():
        raise ValueError("Unexpected label status in known-label training export.")
    cutoff = pd.to_datetime(known["feature_cutoff_time"], utc=True, errors="coerce")
    if cutoff.isna().any() or (pd.to_datetime("2014-11-20T23:59:59Z") > cutoff).any():
        raise ValueError("SRTM predictor availability is not before the sample feature cutoff.")

    # Keep the full-grid audit and the known-label sample export as separate artifacts.
    audit_out = labels.copy()
    audit_out["target_flood_72h"] = [int(v) if pd.notna(v) else "unknown" for v in audit_out["target_flood_72h"]]
    audit_out["binary_supervised_fit_eligible"] = positive | negative

    # Attach geometries for labelled samples only.
    grid = gpd.read_file(PATHS["grid"])
    if grid.crs is None or "cell_id" not in grid.columns:
        raise ValueError("100 m grid lacks CRS or cell_id.")
    if grid["cell_id"].duplicated().any():
        raise ValueError("100 m grid contains duplicate cell IDs.")
    sample_gdf = grid[["cell_id", "geometry"]].merge(known, on="cell_id", how="right", validate="one_to_one")
    sample_gdf = gpd.GeoDataFrame(sample_gdf, geometry="geometry", crs=grid.crs)
    if sample_gdf.geometry.isna().any() or sample_gdf.geometry.is_empty.any():
        raise ValueError("One or more labelled samples have no grid geometry.")

    # Preserve the existing feature-availability audit; it remains specific to
    # the positive-candidate feature review. No imputation is performed here.
    report = read_json(PATHS["sample_report"])
    report["status"] = "LABELS_AVAILABLE_FOR_SINGLE_EVENT_SPATIAL_BENCHMARK_ONLY"
    report["created_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["label_counts"] = {
        "confirmed_positive": positive_count,
        "assessed_not_flooded": negative_count,
        "unknown": unknown_count,
        "mask_only_cell_ids_excluded_from_label_audit": len(mask_only_ids),
        "mask_only_positive_candidates_excluded": mask_only_positive,
        "mask_only_assessed_not_flooded_candidates_excluded": mask_only_negative,
        "labelled_samples_total": positive_count + negative_count,
        "positive_overlap_threshold_pct": POSITIVE_THRESHOLD_PCT,
        "negative_assessed_coverage_threshold_pct": NEGATIVE_COVERAGE_THRESHOLD_PCT,
    }
    report["fit_eligibility"] = {
        "binary_supervised_fit_ready": True,
        "spatial_benchmark_ready": True,
        "event_held_out_validation_ready": False,
        "operational_72h_forecast_ready": False,
        "observed_label_classes": [0, 1],
        "reason_not_operational_forecast_ready": (
            "The only issue time is hypothetical/back-calculated. The dataset supports a single-event "
            "retrospective spatial benchmark at the 2018-09-20 observation snapshot, not operational "
            "72-hour forecast skill or unseen-event generalisation."
        ),
    }
    report["assessed_mask_audit"] = {
        "status": mask_report["status"],
        "image_coverage_pct_of_aoi": mask_report.get("image_coverage_pct_of_aoi"),
        "explicit_not_analysed_pct_of_aoi": mask_report.get("explicit_not_analysed_pct_of_aoi"),
        "unclassified_aoi_gap_pct": mask_report.get("unclassified_aoi_gap_pct"),
        "flood_area_outside_assessed_mask_pct": mask_report.get("flood_area_outside_assessed_mask_pct"),
        "positive_candidates_10pct": positive_count,
        "assessed_not_flooded_candidates_90pct": negative_count,
        "mask_json_sha256": sha256(PATHS["mask_json"]),
        "mask_csv_sha256": sha256(PATHS["mask_csv"]),
    }
    report["validation_scope"] = {
        "primary": "spatially blocked evaluation within one 2018 event snapshot",
        "event_held_out": "not available; only one event has time-specific georeferenced labels",
        "prediction_time_status": "HYPOTHETICAL_BACK_CALCULATED_NOT_AN_OBSERVED_OPERATIONAL_ISSUE_TIME",
        "claim_limit": "Do not describe results as operational 72-hour forecast skill or unseen-event generalisation.",
    }

    # Stage all outputs before replacing the existing files.
    ML.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    staged: list[tuple[Path, Path]] = []
    temp_paths: list[Path] = []
    try:
        for key, frame in (("label_audit", audit_out), ("training_samples_csv", known)):
            dest = OUTPUTS[key]
            tmp = dest.with_name(f".{dest.name}.{os.getpid()}.tmp")
            frame.to_csv(tmp, index=False)
            staged.append((tmp, dest))
            temp_paths.append(tmp)

        gpkg_dest = OUTPUTS["training_samples_gpkg"]
        gpkg_tmp = gpkg_dest.with_name(f".{gpkg_dest.stem}.{os.getpid()}.tmp.gpkg")
        if gpkg_tmp.exists():
            gpkg_tmp.unlink()
        sample_gdf.to_file(gpkg_tmp, layer="training_samples", driver="GPKG", index=False)
        staged.append((gpkg_tmp, gpkg_dest))
        temp_paths.append(gpkg_tmp)

        report_dest = OUTPUTS["sample_report"]
        report_tmp = report_dest.with_name(f".{report_dest.name}.{os.getpid()}.tmp")
        report_tmp.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        staged.append((report_tmp, report_dest))
        temp_paths.append(report_tmp)

        # Read-back checks the staged spatial artifact before replacing any output.
        readback = gpd.read_file(gpkg_tmp, layer="training_samples")
        if len(readback) != len(known) or readback["sample_id"].duplicated().any():
            raise RuntimeError("Staged GeoPackage read-back failed row-count or sample-ID checks.")
        if set(pd.to_numeric(readback["target_flood_72h"], errors="coerce").dropna().astype(int).unique()) != {0, 1}:
            raise RuntimeError("Staged GeoPackage does not preserve both target classes.")

        for tmp, dest in staged:
            os.replace(tmp, dest)
    finally:
        for tmp in temp_paths:
            if tmp.exists():
                tmp.unlink()

    print("\nEMSR314 ASSESSED-MASK LABEL INTEGRATION")
    print("Status: LABELS_AVAILABLE_FOR_SINGLE_EVENT_SPATIAL_BENCHMARK_ONLY")
    print(f"Confirmed positive labels: {positive_count:,}")
    print(f"Assessed-not-flooded labels: {negative_count:,}")
    print(f"Unknown labels retained: {unknown_count:,}")
    print(f"Modelling sample rows: {len(known):,}")
    print("Both target classes present: yes")
    print("SRTM feature values imputed: 0")
    print("Event-held-out validation available: no (one labelled event)")
    print("Operational 72-hour forecast claim supported: no (issue time is hypothetical)")
    print("Updated outputs:")
    for path in OUTPUTS.values():
        print("-", path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
