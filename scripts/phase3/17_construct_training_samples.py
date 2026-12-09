from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd


# Save as:
# scripts/phase3/17_construct_training_samples.py
#
# Run from the nigeria-flood-watch repository root:
# python scripts/phase3/17_construct_training_samples.py
#
# This script creates an auditable, non-fit-ready sample set. The current
# target evidence supports provisional positive candidates only; it does
# not support confirmed negatives or a binary supervised training run.

CRS = "EPSG:32632"
FORECAST_HORIZON_HOURS = 72
POSITIVE_OVERLAP_THRESHOLD = 0.10
SENSITIVITY_THRESHOLDS = (0.05, 0.10, 0.25)
SPATIAL_BLOCK_SIZE_M = 1000
GRID_CELLS_PER_BLOCK = SPATIAL_BLOCK_SIZE_M // 100

# SRTM 1-arc-second global data became publicly available on 2014-11-20.
# Use the end of that UTC date as a conservative availability timestamp.
SRTM_AVAILABLE_AT_UTC = "2014-11-20T23:59:59+00:00"

ROOT_MARKERS = ("data", "docs", "scripts")

PATHS = {
    "grid": Path("data/processed/ml/candidate_grids/grid_100m.gpkg"),
    "lga": Path("data/processed/lokoja_lga_boundary.geojson"),
    "event_aoi": Path("data/processed/lokoja_local_analysis_extent.geojson"),
    "flood_polygons": Path(
        "data/processed/ml/derived/"
        "emsr314_2018_flood_polygons_repaired.gpkg"
        ),
    "static_features": Path(
        "data/processed/ml/features/static/static_grid_features.csv"
    ),
    "static_coverage": Path(
        "data/processed/ml/features/static/static_feature_coverage_report.json"
    ),
    "feature_dictionary": Path("data/processed/ml/feature_dictionary.csv"),
    "static_methodology": Path("docs/STATIC_FEATURES_METHODOLOGY.md"),
    "target_audit": Path("data/processed/ml/target_feasibility_audit.json"),
    "event_catalogue": Path(
        "data/processed/ml/historical_flood_event_catalogue.csv"
    ),
    "glofas_availability": Path(
        "data/processed/ml/glofas_availability_assessment.csv"
    ),
    "chirps_availability": Path(
        "data/processed/chirps/chirps_temporal_availability_assessment.json"
    ),
    "hydrorivers_metadata": Path(
        "data/processed/ml/features/static/lokoja_hydrorivers_network_metadata.json"
    ),
}

OUTPUT_DIR = Path("data/processed/ml")
OUTPUTS = {
    "samples_gpkg": OUTPUT_DIR / "training_samples.gpkg",
    "samples_csv": OUTPUT_DIR / "training_samples.csv",
    "label_audit": OUTPUT_DIR / "sample_label_audit.csv",
    "feature_audit": OUTPUT_DIR / "feature_availability_audit.csv",
    "report": OUTPUT_DIR / "sample_construction_report.json",
}

# These are the SRTM-derived static features documented by the project's
# static-feature methodology. HydroRIVERS distance is withheld from the
# strict September 2018 snapshot because the repository does not demonstrate
# that the source vintage was available by the hypothetical issue time.
STATIC_PREDICTORS = [
    "elevation_mean_m",
    "elevation_min_m",
    "slope_mean_deg",
    "aspect_sin_mean",
    "aspect_cos_mean",
    "aspect_circular_mean_deg",
    "aspect_resultant_length",
]

STATIC_SOURCE = "USGS/SRTMGL1_003 (SRTM V3 / SRTM Plus)"
STATIC_SOURCE_PATH = (
    "data/raw/srtm/lokoja_srtm_elevation_30m_utm32n.tif"
)
STATIC_SOURCE_URL = (
    "https://www.usgs.gov/publications/shuttle-radar-topography-mission-srtm"
)

TARGET_SOURCE_ID = (
    "EMSR314_observed_event_a|dmg_src_id=2|COSMO-SkyMed"
)
LABEL_METHOD_VERSION = "EMSR314_positive_overlap_10pct_v1_provisional"


def find_repository_root(script_path: Path) -> Path:
    resolved = script_path.resolve()
    for candidate in (resolved.parent, *resolved.parents):
        if all((candidate / marker).is_dir() for marker in ROOT_MARKERS):
            return candidate
    raise RuntimeError(
        "Repository root not found. Expected a parent directory containing "
        "data/, docs/ and scripts/."
    )


ROOT = find_repository_root(Path(__file__))


def absolute(relative_path: Path) -> Path:
    return ROOT / relative_path


def require_inputs() -> None:
    missing = [
        str(path)
        for path in PATHS.values()
        if not absolute(path).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            "Required Task 7 input(s) are missing; no outputs were written:\n"
            + "\n".join(f"- {item}" for item in missing)
        )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def union_from_vector(path: Path, label: str, target_crs: str):
    layer = gpd.read_file(path)
    if layer.empty:
        raise ValueError(f"{label} is empty: {path}")
    if layer.crs is None:
        raise ValueError(f"{label} has no CRS: {path}")
    layer = layer.to_crs(target_crs)
    geometries = layer.geometry.dropna()
    geometries = geometries[~geometries.is_empty]
    if geometries.empty:
        raise ValueError(f"{label} has no usable geometry: {path}")
    invalid = int((~geometries.is_valid).sum())
    if invalid:
        raise ValueError(
            f"{label} contains {invalid} invalid geometries. "
            "Resolve the source geometry before sample construction."
        )
    return geometries.union_all()


def parse_utc(value: str, field_name: str) -> datetime:
    if not value or value.lower() == "unknown":
        raise ValueError(f"{field_name} is missing or unknown: {value!r}")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field_name} must include a UTC offset: {value}")
    return parsed.astimezone(timezone.utc)


def load_event_schedule() -> dict[str, Any]:
    audit = read_json(absolute(PATHS["target_audit"]))
    target_name = audit.get("target_name")
    horizon = audit.get("forecast_horizon_hours")
    event = audit.get("2018", {})

    if target_name != "flood_presence_at_72h":
        raise ValueError(f"Unexpected target name: {target_name!r}")
    if horizon != FORECAST_HORIZON_HOURS:
        raise ValueError(f"Expected a 72-hour target; found {horizon!r}")

    issue_time = parse_utc(
        event.get("hypothetical_issue_time_utc", ""),
        "2018 hypothetical issue time",
    )
    observation_time = parse_utc(
        event.get("observation_time_utc", ""),
        "2018 observation time",
    )

    elapsed_hours = (observation_time - issue_time).total_seconds() / 3600
    if elapsed_hours != FORECAST_HORIZON_HOURS:
        raise ValueError(
            "The audited 2018 prediction/observation pair is not exactly "
            f"72 hours apart: {elapsed_hours} hours."
        )

    source_link = event.get("polygon_source_link", {})
    if source_link.get("feature_count") != 1509:
        raise ValueError("Expected 1,509 EMSR314 flood polygons.")
    if source_link.get("source_id_counts") != {"2": 1509}:
        raise ValueError(
            "The audited target source link no longer confirms all polygons "
            "as dmg_src_id=2."
        )
    if source_link.get("source_name") != "COSMO-SkyMed":
        raise ValueError("Unexpected 2018 target source name.")

    event_catalogue = pd.read_csv(
        absolute(PATHS["event_catalogue"]),
        dtype=str,
        keep_default_na=False,
    )
    event_rows = event_catalogue.loc[
        event_catalogue["event_id"] == "LOKOJA_FLOOD_2018"
    ]
    if len(event_rows) != 1:
        raise ValueError(
            "Expected exactly one LOKOJA_FLOOD_2018 event-catalogue record."
        )
    suitability = event_rows.iloc[0].get("target_72h_suitability", "")
    if "candidate single-time positive snapshot only" not in suitability:
        raise ValueError(
            "The event catalogue no longer identifies 2018 as a single-time "
            "positive-snapshot candidate. Review the target evidence first."
        )

    return {
        "event_id": "LOKOJA_FLOOD_2018",
        "prediction_time": issue_time.isoformat(),
        "feature_cutoff_time": issue_time.isoformat(),
        "target_time": observation_time.isoformat(),
        "target_window_start": observation_time.isoformat(),
        "target_window_end": observation_time.isoformat(),
        "prediction_time_status": (
            "HYPOTHETICAL_BACK_CALCULATED_FROM_OBSERVATION_NOT_AN_OBSERVED_ISSUE"
        ),
        "target_source_id": TARGET_SOURCE_ID,
        "target_source_feature_count": 1509,
        "target_source_link_status": source_link.get("status", ""),
        "target_observation_confidence": "high",
        "event_mapped_extent_confidence": "moderate",
        "target_confidence_for_positive_candidates": "moderate",
        "target_label_method_version": LABEL_METHOD_VERSION,
        "target_definition": audit.get("target_definition", ""),
    }


def load_and_validate_grid(lga_union) -> gpd.GeoDataFrame:
    grid_path = absolute(PATHS["grid"])
    grid = gpd.read_file(grid_path)
    if grid.empty:
        raise ValueError(f"Candidate grid is empty: {grid_path}")
    if grid.crs is None:
        raise ValueError("Candidate grid has no CRS.")

    grid = grid.to_crs(CRS)
    required = {"cell_id", "row", "col"}
    missing = sorted(required - set(grid.columns))
    if missing:
        raise ValueError(f"Candidate grid is missing fields: {missing}")

    if grid["cell_id"].isna().any() or grid["cell_id"].duplicated().any():
        raise ValueError("Candidate grid cell_id values are missing or duplicated.")

    grid["row"] = pd.to_numeric(grid["row"], errors="raise").astype(int)
    grid["col"] = pd.to_numeric(grid["col"], errors="raise").astype(int)

    if (grid["row"] < 0).any() or (grid["col"] < 0).any():
        raise ValueError("Grid row and col indices must be non-negative.")

    # Re-intersect with the validated full Lokoja LGA boundary. The separate
    # EMSR314 event AOI is retained only as an audit/context field, not as a
    # valid observation mask or a predictor.
    lga_intersection = grid.geometry.intersection(lga_union).area
    grid_area = grid.geometry.area
    if (grid_area <= 0).any():
        raise ValueError("Candidate grid contains zero-area cells.")

    grid["lga_cover_pct"] = (lga_intersection / grid_area * 100).round(6)
    grid = grid.loc[grid["lga_cover_pct"] > 0].copy()

    if grid.empty:
        raise ValueError("No candidate grid cells intersect the validated LGA.")

    wrong_area = ~np.isclose(grid.geometry.area.to_numpy(), 10000.0, atol=1.0)
    if wrong_area.any():
        raise ValueError(
            "The candidate grid contains cells that are not 100 m x 100 m "
            "within a 1 m² area tolerance."
        )

    grid["sample_cell_area_m2"] = grid.geometry.area.astype(float)
    return grid.reset_index(drop=True)


def add_event_aoi_coverage(
    grid: gpd.GeoDataFrame,
    event_aoi_union,
) -> gpd.GeoDataFrame:
    out = grid.copy()
    if event_aoi_union is None:
        out["event_aoi_cover_pct"] = np.nan
    else:
        overlap = out.geometry.intersection(event_aoi_union).area
        out["event_aoi_cover_pct"] = (
            overlap / out.geometry.area * 100
        ).round(6)
    return out


def load_and_validate_flood_polygons() -> gpd.GeoDataFrame:
    path = absolute(PATHS["flood_polygons"])

    if not path.is_file():
        raise FileNotFoundError(
            f"Repaired flood polygon GeoPackage not found: {path}"
        )

    polygons = gpd.read_file(
        path,
        layer="flood_polygons_repaired",
    )
    if len(polygons) != 1509:
        raise ValueError(
            f"Expected 1,509 2018 flood polygons; found {len(polygons)}."
        )
    if "dmg_src_id" not in polygons.columns:
        raise ValueError("2018 flood polygons lack dmg_src_id.")
    source_ids = polygons["dmg_src_id"].astype(str).str.strip()
    if source_ids.isna().any() or set(source_ids.unique()) != {"2"}:
        raise ValueError(
            "Every 2018 flood polygon must retain dmg_src_id=2."
        )
    if polygons.crs is None:
        raise ValueError("2018 flood polygon layer has no CRS.")

    polygons = polygons.to_crs(CRS)
    geometries = polygons.geometry.dropna()
    geometries = geometries[~geometries.is_empty]
    if len(geometries) != 1509:
        raise ValueError("One or more flood polygons have empty geometry.")
    if (~geometries.is_valid).any():
        raise ValueError(
            "The flood polygon layer contains invalid geometries. "
            "Do not repair them silently during sample construction."
        )
    return polygons


def add_label_evidence(
    grid: gpd.GeoDataFrame,
    flood_union,
    schedule: dict[str, Any],
) -> gpd.GeoDataFrame:
    out = grid.copy()
    intersection_area = out.geometry.intersection(flood_union).area
    out["flood_overlap_pct"] = (
        intersection_area / out.geometry.area * 100
    ).clip(lower=0, upper=100).round(6)

    for threshold in SENSITIVITY_THRESHOLDS:
        suffix = int(threshold * 100)
        out[f"positive_candidate_{suffix}pct"] = (
            out["flood_overlap_pct"] >= threshold * 100
        )

    positive = (
        out["flood_overlap_pct"]
        >= POSITIVE_OVERLAP_THRESHOLD * 100
    )

    out["target_flood_72h"] = np.where(positive, 1, np.nan)
    out["target_confidence"] = np.where(
        positive,
        schedule["target_confidence_for_positive_candidates"],
        "unknown",
    )
    out["target_source_id"] = schedule["target_source_id"]
    out["label_method_version"] = schedule["target_label_method_version"]

    # The source footprint includes a Not Analysed - No data feature and the
    # project has no verified complete assessed-not-flooded mask. Thus zero
    # mapped overlap cannot be interpreted as a dry/negative label.
    reasons = np.full(
        len(out),
        "no_mapped_flood_overlap_and_no_verified_assessed_not_flooded_mask",
        dtype=object,
    )
    partial = (
        (out["flood_overlap_pct"] > 0)
        & (out["flood_overlap_pct"] < POSITIVE_OVERLAP_THRESHOLD * 100)
    )
    reasons[partial.to_numpy()] = (
        "mapped_flood_overlap_below_provisional_10pct_threshold; "
        "negative_not_supported_without_assessed_mask"
    )
    outside_event_aoi = out["event_aoi_cover_pct"].fillna(0) <= 0
    no_overlap = out["flood_overlap_pct"] <= 0
    outside = (outside_event_aoi & no_overlap).to_numpy()
    reasons[outside] = (
        "outside_event_analysis_aoi_and_no_assessed_not_flooded_mask"
    )
    reasons[positive.to_numpy()] = (
        "provisional_positive_candidate_at_or_above_10pct_flood_polygon_overlap"
    )

    out["target_label_reason"] = reasons
    out["target_label_status"] = np.where(
        positive,
        "PROVISIONAL_POSITIVE_CANDIDATE",
        "UNKNOWN_NOT_A_CONFIRMED_NEGATIVE",
    )
    out["negative_label_status"] = (
        "NOT_ASSIGNED_NO_VERIFIED_ASSESSED_NOT_FLOODED_MASK"
    )
    out["target_observation_time_utc"] = schedule["target_time"]
    out["event_id"] = schedule["event_id"]
    out["prediction_time"] = schedule["prediction_time"]
    out["feature_cutoff_time"] = schedule["feature_cutoff_time"]
    out["target_window_start"] = schedule["target_window_start"]
    out["target_window_end"] = schedule["target_window_end"]
    out["prediction_time_status"] = schedule["prediction_time_status"]

    return out


def load_static_features() -> tuple[pd.DataFrame, str]:
    path = absolute(PATHS["static_features"])
    static = pd.read_csv(path)

    required = {"cell_id", *STATIC_PREDICTORS, "distance_to_hydrorivers_channel_m"}
    missing = sorted(required - set(static.columns))
    if missing:
        raise ValueError(
            f"Static feature table is missing required fields: {missing}"
        )
    if static["cell_id"].isna().any() or static["cell_id"].duplicated().any():
        raise ValueError(
            "static_grid_features.csv contains missing or duplicate cell_id values."
        )

    coverage = read_json(absolute(PATHS["static_coverage"]))
    if coverage.get("status") != "PASS":
        raise ValueError("Static feature coverage report is not PASS.")
    expected_count = coverage.get("grid_cell_count")
    reported_rows = coverage.get("qa", {}).get("output_rows")
    if expected_count != len(static) or reported_rows != len(static):
        raise ValueError(
            "Static feature CSV row count does not agree with its coverage report."
        )

    dictionary = pd.read_csv(
        absolute(PATHS["feature_dictionary"]),
        dtype=str,
        keep_default_na=False,
    )
    if "feature_name" not in dictionary.columns:
        raise ValueError("Feature dictionary lacks feature_name.")
    dictionary_names = set(dictionary["feature_name"].astype(str))
    if not set(STATIC_PREDICTORS).issubset(dictionary_names):
        raise ValueError(
            "One or more selected SRTM predictors are absent from the "
            "master feature dictionary."
        )

    for feature in STATIC_PREDICTORS + ["distance_to_hydrorivers_channel_m"]:
        static[feature] = pd.to_numeric(static[feature], errors="coerce")

    return static, sha256_file(path)


def make_sample_id(event_id: str, cell_id: str, prediction_time: str) -> str:
    identity = f"{event_id}|{cell_id}|{prediction_time}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]


def build_spatial_and_temporal_groups(
    frame: gpd.GeoDataFrame,
    schedule: dict[str, Any],
) -> gpd.GeoDataFrame:
    out = frame.copy()
    block_rows = out["row"] // GRID_CELLS_PER_BLOCK
    block_cols = out["col"] // GRID_CELLS_PER_BLOCK
    out["spatial_block_id"] = [
        f"sb{SPATIAL_BLOCK_SIZE_M}m_r{r:05d}_c{c:05d}"
        for r, c in zip(block_rows, block_cols)
    ]
    target_date = schedule["target_time"][:10].replace("-", "")
    out["temporal_group_id"] = (
        f"{schedule['event_id']}__{target_date}"
    )
    out["spatial_block_size_m"] = SPATIAL_BLOCK_SIZE_M
    return out


def make_feature_availability_audit(
    all_samples: gpd.GeoDataFrame,
    positive_samples: gpd.GeoDataFrame,
    static_sha256: str,
    cutoff_time: datetime,
) -> pd.DataFrame:
    records: list[dict[str, Any]] = []

    for feature in STATIC_PREDICTORS:
        values = positive_samples[feature]
        valid_count = int(values.notna().sum())
        missing_count = int(values.isna().sum())
        coverage = (
            round(valid_count / len(positive_samples) * 100, 4)
            if len(positive_samples) else 0.0
        )
        available_at = parse_utc(
            SRTM_AVAILABLE_AT_UTC,
            "SRTM available-at timestamp",
        )
        if available_at > cutoff_time:
            raise RuntimeError(
                f"Static feature {feature} is not available by the cutoff."
            )
        records.append({
            "feature_name": feature,
            "feature_family": "static_terrain",
            "source_dataset": STATIC_SOURCE,
            "source_path": STATIC_SOURCE_PATH,
            "source_available_at_utc": SRTM_AVAILABLE_AT_UTC,
            "available_at_precision": "conservative end of documented release date",
            "eligible_for_2018_issue_time": True,
            "decision": "INCLUDED_AS_STATIC_PREDICTOR",
            "decision_reason": (
                "Derived from SRTM 1-arc-second global elevation data, "
                "publicly available before the 2018 hypothetical issue time. "
                "The value is static and does not use event imagery."
            ),
            "feature_in_training_samples": True,
            "candidate_grid_cell_count": len(all_samples),
            "valid_candidate_grid_values": int(all_samples[feature].notna().sum()),
            "missing_candidate_grid_values": int(all_samples[feature].isna().sum()),
            "candidate_grid_coverage_pct": round(
                all_samples[feature].notna().mean() * 100, 4
            ),
            "positive_candidate_sample_count": len(positive_samples),
            "valid_positive_sample_values": valid_count,
            "missing_positive_sample_values": missing_count,
            "positive_sample_coverage_pct": coverage,
            "value_status": "MEASURED; missing values remain null without imputation",
            "snapshot_file_sha256": static_sha256,
            "source_url": STATIC_SOURCE_URL,
        })

    # This feature exists in the current feature table but is not eligible
    # for the strict 2018 sample: its availability by the hypothetical
    # prediction time is not demonstrated by the retained repository evidence.
    records.append({
        "feature_name": "distance_to_hydrorivers_channel_m",
        "feature_family": "static_hydrography",
        "source_dataset": "HydroRIVERS v1.0 Africa",
        "source_path": (
            "data/processed/ml/features/static/"
            "distance_to_hydrorivers_channel_m.csv"
        ),
        "source_available_at_utc": "",
        "available_at_precision": "source documentation dated 2019-10; exact publication time not asserted",
        "eligible_for_2018_issue_time": False,
        "decision": "EXCLUDED_AVAILABILITY_NOT_PROVEN_BY_ISSUE",
        "decision_reason": (
            "HydroRIVERS v1.0 technical documentation is dated October 2019. "
            "The repository does not establish that this source vintage was "
            "available by the hypothetical 2018-09-17 issue time. It is "
            "therefore withheld under the strict as-of rule, although it may "
            "remain useful for later-period or contextual analyses."
        ),
        "feature_in_training_samples": False,
        "candidate_grid_cell_count": len(all_samples),
        "valid_candidate_grid_values": int(
            all_samples["distance_to_hydrorivers_channel_m"].notna().sum()
        ),
        "missing_candidate_grid_values": int(
            all_samples["distance_to_hydrorivers_channel_m"].isna().sum()
        ),
        "candidate_grid_coverage_pct": round(
            all_samples["distance_to_hydrorivers_channel_m"].notna().mean() * 100, 4
        ),
        "positive_candidate_sample_count": len(positive_samples),
        "valid_positive_sample_values": int(
            positive_samples["distance_to_hydrorivers_channel_m"].notna().sum()
        ),
        "missing_positive_sample_values": "not_applicable_withheld",
        "positive_sample_coverage_pct": "",
        "value_status": "PRESENT_IN_SOURCE_TABLE_BUT_WITHHELD_FROM_2018_PREDICTORS",
        "snapshot_file_sha256": "",
        "source_url": "https://data.hydrosheds.org/file/technical-documentation/HydroRIVERS_TechDoc_v10.pdf",
    })

    excluded_features = [
        {
            "feature_name": "CHIRPS_v3_DAILY_RNL",
            "feature_family": "dynamic_rainfall",
            "source_dataset": "CHIRPS v3 DAILY_RNL historical reanalysis",
            "source_path": "data/processed/ml/features/dynamic/rainfall/chirps_v3_rnl_201809/",
            "source_available_at_utc": "2025-01-01",
            "available_at_precision": "product operational start date; not an exact daily file publication timestamp",
            "decision": "EXCLUDED_RETROSPECTIVE_REANALYSIS",
            "decision_reason": (
                "CHIRPS v3 became operational in January 2025. The retained "
                "2018 DAILY_RNL values are later back-processed data and are "
                "not as-issued rainfall predictors for September 2018."
            ),
            "source_url": "https://www.chc.ucsb.edu/data/chirps3",
        },
        {
            "feature_name": "CHIRPS_v2_Preliminary_Daily",
            "feature_family": "dynamic_rainfall",
            "source_dataset": "CHIRPS v2 preliminary daily candidate",
            "source_path": "data/processed/chirps/chirps_temporal_availability_assessment.json (Task 5 timing decision)",
            "source_available_at_utc": "",
            "available_at_precision": "not established from retained evidence",
            "decision": "EXCLUDED_CONDITIONAL_CANDIDATE_UNVERIFIED_VINTAGE",
            "decision_reason": (
                "The Task 5 review identifies a conditional candidate only. "
                "HTTP Last-Modified metadata does not prove first publication "
                "or historical ingestion by the issue time."
            ),
            "source_url": "https://www.chc.ucsb.edu/news/announcement/313",
        },
        {
            "feature_name": "GloFAS_Historical_Consolidated",
            "feature_family": "dynamic_discharge",
            "source_dataset": "cems-glofas-historical",
            "source_path": "data/raw/glofas/multiyear/",
            "source_available_at_utc": "",
            "available_at_precision": "per-file publication/ingestion timestamp not retained",
            "decision": "EXCLUDED_AS_ISSUED_VINTAGE_UNVERIFIED",
            "decision_reason": (
                "The local consolidated historical archive has no per-file "
                "CDS receipt or as-issued publication/ingestion timestamp. "
                "Its approximate two-month latency is not a substitute for "
                "the exact availability time of each value."
            ),
            "source_url": "https://ewds.climate.copernicus.eu/datasets/cems-glofas-historical?tab=overview",
        },
        {
            "feature_name": "GloFAS_Operational_Forecast",
            "feature_family": "dynamic_discharge_forecast",
            "source_dataset": "cems-glofas-forecast",
            "source_path": "data/raw/glofas/ (no locally validated forecast archive)",
            "source_available_at_utc": "2019-11-05",
            "available_at_precision": "archive start date",
            "decision": "EXCLUDED_ARCHIVE_STARTS_AFTER_ISSUE_TIME",
            "decision_reason": (
                "The operational river-discharge forecast archive begins "
                "on 2019-11-05, after the hypothetical 2018 issue time. "
                "No local forecast run is validated."
            ),
            "source_url": "https://ewds.climate.copernicus.eu/datasets/cems-glofas-forecast?tab=overview",
        },
        {
            "feature_name": "GloFAS_Medium_Range_Reforecast",
            "feature_family": "dynamic_discharge_reforecast",
            "source_dataset": "cems-glofas-reforecast",
            "source_path": "data/raw/glofas/ (no locally validated reforecast archive)",
            "source_available_at_utc": "",
            "available_at_precision": "first available reforecast reference date is 2023-03-27; exact publication/ingestion timestamp is not established",
            "decision": "EXCLUDED_RETROSPECTIVE_REFORECAST",
            "decision_reason": (
                "The reforecast archive was generated later; retrospective "
                "reference dates do not make the runs available at the "
                "original 2018 issue time. Keep for separately labelled "
                "hindcast/skill analysis only."
            ),
            "source_url": "https://ewds.climate.copernicus.eu/datasets/cems-glofas-reforecast?tab=overview",
        },
    ]

    for item in excluded_features:
        records.append({
            **item,
            "eligible_for_2018_issue_time": False,
            "feature_in_training_samples": False,
            "candidate_grid_cell_count": len(all_samples),
            "valid_candidate_grid_values": 0,
            "missing_candidate_grid_values": 0,
            "candidate_grid_coverage_pct": "",
            "positive_candidate_sample_count": len(positive_samples),
            "valid_positive_sample_values": 0,
            "missing_positive_sample_values": "not_applicable_not_materialised",
            "positive_sample_coverage_pct": "",
            "value_status": "NOT_MATERIALISED_WITHHELD_BY_TEMPORAL_AVAILABILITY_RULE",
            "snapshot_file_sha256": "",
        })

    audit = pd.DataFrame(records)
    audit["feature_cutoff_time_utc"] = cutoff_time.isoformat()
    audit["availability_rule"] = (
        "An included feature must have a documented available_at time "
        "no later than feature_cutoff_time_utc. Excluded features are not "
        "materialised as predictors."
    )
    return audit


def build_sample_frames(
    labelled_grid: gpd.GeoDataFrame,
    static: pd.DataFrame,
    schedule: dict[str, Any],
    static_sha256: str,
) -> tuple[gpd.GeoDataFrame, pd.DataFrame]:
    missing_static = sorted(
        set(STATIC_PREDICTORS) - set(static.columns)
    )
    if missing_static:
        raise ValueError(f"Missing static predictors: {missing_static}")

    join_columns = [
        "cell_id",
        *STATIC_PREDICTORS,
        "distance_to_hydrorivers_channel_m",  # audit-only; withheld from samples
    ]
    joined = labelled_grid.merge(
        static[join_columns],
        on="cell_id",
        how="left",
        validate="one_to_one",
        indicator=True,
    )

    unmatched = int((joined["_merge"] != "both").sum())
    joined = joined.drop(columns=["_merge"])
    if unmatched:
        raise ValueError(
            f"{unmatched} grid cells have no corresponding static-feature row."
        )

    joined = build_spatial_and_temporal_groups(joined, schedule)

    joined["sample_id"] = [
        make_sample_id(
            schedule["event_id"],
            str(cell_id),
            schedule["prediction_time"],
        )
        for cell_id in joined["cell_id"]
    ]
    if joined["sample_id"].duplicated().any():
        raise ValueError("sample_id generation produced duplicates.")

    static_hash_short = static_sha256[:16]
    feature_snapshot_id = f"SRTM_STATIC_{static_hash_short}"
    joined["feature_snapshot_id"] = feature_snapshot_id
    joined["feature_snapshot_sha256"] = static_sha256
    joined["static_feature_available_at_utc"] = SRTM_AVAILABLE_AT_UTC
    joined["dynamic_predictor_snapshot_id"] = "NONE_ELIGIBLE_FOR_2018_ISSUE"
    joined["dynamic_predictor_count"] = 0

    missing_matrix = joined[STATIC_PREDICTORS].isna().to_numpy()
    joined["predictor_missing_count"] = missing_matrix.sum(axis=1).astype(int)
    feature_names = np.asarray(STATIC_PREDICTORS, dtype=object)
    joined["predictor_missing_names"] = [
        ";".join(feature_names[mask].tolist())
        for mask in missing_matrix
    ]

    positive = joined.loc[joined["target_flood_72h"] == 1].copy()
    if positive.empty:
        raise ValueError(
            "No positive candidates met the provisional 10% overlap rule. "
            "Inspect grid/polygon CRS and overlap evidence; no output written."
        )

    positive["target_flood_72h"] = positive["target_flood_72h"].astype("int8")
    positive["target_source_id"] = schedule["target_source_id"]
    positive["target_confidence_reason"] = (
        "Moderate: exact COSMO-SkyMed image acquisition time and polygon "
        "source link are verified; mapped-extent confidence remains moderate."
    )
    positive["target_window_type"] = "single_valid_instant_not_interval"
    positive["target_source_observation_time_utc"] = schedule["target_time"]
    positive["binary_supervised_fit_eligible"] = False
    positive["sample_table_status"] = (
        "PROVISIONAL_POSITIVE_ONLY_CANDIDATES_NOT_FIT_READY"
    )

    # Keep missing values explicit. No imputation or synthetic negatives.
    cutoff = parse_utc(
        schedule["feature_cutoff_time"],
        "feature cutoff time",
    )
    available_at = parse_utc(
        SRTM_AVAILABLE_AT_UTC,
        "SRTM feature availability",
    )
    if available_at > cutoff:
        raise RuntimeError(
            "At least one included static predictor is not available by cutoff."
        )

    # Enforce that no unknown label reaches the supervised candidate table.
    if positive["target_flood_72h"].isna().any():
        raise RuntimeError("Unknown target labels leaked into training_samples.")
    if not positive["target_flood_72h"].eq(1).all():
        raise RuntimeError("Unexpected non-positive label in candidate samples.")

    # The current target evidence has no confirmed negatives. This set is
    # therefore a positive-candidate archive, not a binary-fit-ready dataset.
    label_classes = sorted(
        int(value) for value in positive["target_flood_72h"].dropna().unique()
    )
    if label_classes != [1]:
        raise RuntimeError(
            f"Unexpected current positive label classes: {label_classes}"
        )

    return positive, joined


def make_label_audit(joined: gpd.GeoDataFrame) -> pd.DataFrame:
    columns = [
        "sample_id",
        "cell_id",
        "row",
        "col",
        "lga_cover_pct",
        "event_aoi_cover_pct",
        "flood_overlap_pct",
        "positive_candidate_5pct",
        "positive_candidate_10pct",
        "positive_candidate_25pct",
        "event_id",
        "prediction_time",
        "feature_cutoff_time",
        "target_window_start",
        "target_window_end",
        "prediction_time_status",
        "target_observation_time_utc",
        "target_flood_72h",
        "target_confidence",
        "target_source_id",
        "target_label_status",
        "target_label_reason",
        "negative_label_status",
        "label_method_version",
        "spatial_block_id",
        "temporal_group_id",
        "feature_snapshot_id",
        "static_feature_available_at_utc",
        "predictor_missing_count",
        "predictor_missing_names",
    ]
    audit = pd.DataFrame(joined[columns].copy())
    audit["target_flood_72h"] = [
        int(value) if pd.notna(value) else "unknown"
        for value in audit["target_flood_72h"]
    ]
    audit["binary_supervised_fit_eligible"] = False
    return audit


def validate_glofas_and_chirps_assessments(cutoff_time: datetime) -> None:
    glofas_path = absolute(PATHS["glofas_availability"])
    glofas = pd.read_csv(glofas_path)
    required = {
        "product_class",
        "strict_september_2018_issue_time_eligibility",
    }
    if not required.issubset(glofas.columns):
        raise ValueError("GloFAS availability assessment schema is incomplete.")
    expected = {
        "HISTORICAL_DISCHARGE_REANALYSIS",
        "OPERATIONAL_FORECAST",
        "MEDIUM_RANGE_REFORECAST",
    }
    if set(glofas["product_class"].astype(str)) != expected:
        raise ValueError(
            "GloFAS availability assessment does not contain the three "
            "expected product classes."
        )
    glofas_status = dict(zip(
        glofas["product_class"].astype(str),
        glofas["strict_september_2018_issue_time_eligibility"].astype(str),
    ))
    if "NOT ESTABLISHED" not in glofas_status.get(
        "HISTORICAL_DISCHARGE_REANALYSIS", ""
    ).upper():
        raise ValueError(
            "GloFAS historical availability status changed; review before use."
        )
    if "NO" not in glofas_status.get("OPERATIONAL_FORECAST", "").upper():
        raise ValueError(
            "GloFAS operational forecast status changed; review before use."
        )
    if "NO" not in glofas_status.get("MEDIUM_RANGE_REFORECAST", "").upper():
        raise ValueError(
            "GloFAS reforecast status changed; review before use."
        )

    chirps = read_json(absolute(PATHS["chirps_availability"]))
    if "training_feature_decisions" not in chirps:
        raise ValueError("CHIRPS availability assessment lacks feature decisions.")
    # The retained Task 5 decision is a required input to this sample build:
    # current v3 RNL is retrospective-only for 2018 and v2 preliminary remains
    # conditional until historical publication/ingestion is verified.
    v3_decisions = [
        row for row in chirps["training_feature_decisions"]
        if "DAILY_RNL" in str(row.get("proposed_feature_family", ""))
    ]
    if not v3_decisions:
        raise ValueError("Could not verify the Task 5 CHIRPS v3 RNL decision.")
    if not any(
        "RETROSPECTIVE_ONLY" in str(row.get("decision", "")).upper()
        for row in v3_decisions
    ):
        raise ValueError(
            "Task 5 no longer marks CHIRPS v3 DAILY_RNL as retrospective-only. "
            "Review the timing evidence before proceeding."
        )

    methodology_text = absolute(PATHS["static_methodology"]).read_text(
        encoding="utf-8"
    )
    if "SRTM" not in methodology_text or "HydroRIVERS v1.0" not in methodology_text:
        raise ValueError(
            "Static feature methodology no longer documents the expected "
            "SRTM and HydroRIVERS sources."
        )

    hydro_meta = read_json(absolute(PATHS["hydrorivers_metadata"]))
    if "hydrorivers" not in json.dumps(hydro_meta).lower():
        raise ValueError("HydroRIVERS metadata does not identify its source dataset.")

    _ = cutoff_time  # The cutoff is explicitly recorded in the output rows.


def write_geopackage(samples: gpd.GeoDataFrame, destination: Path) -> None:
    temporary = destination.with_name(
        f".{destination.stem}.tmp{destination.suffix}"
    )
    if temporary.exists():
        temporary.unlink()
    samples.to_file(
        temporary,
        layer="training_samples",
        driver="GPKG",
        index=False,
    )
    temporary.replace(destination)


def main() -> None:
    print(f"Repository root: {ROOT}")
    print("Checking Task 7 inputs...")
    require_inputs()

    schedule = load_event_schedule()
    cutoff_time = parse_utc(
        schedule["feature_cutoff_time"],
        "feature cutoff time",
    )
    validate_glofas_and_chirps_assessments(cutoff_time)

    print("Loading and intersecting the validated Lokoja LGA grid...")
    lga_union = union_from_vector(
        absolute(PATHS["lga"]),
        "Validated Lokoja LGA boundary",
        CRS,
    )
    event_aoi_union = union_from_vector(
        absolute(PATHS["event_aoi"]),
        "EMSR314 event analysis AOI",
        CRS,
    )
    grid = load_and_validate_grid(lga_union)
    grid = add_event_aoi_coverage(grid, event_aoi_union)

    print("Checking 2018 flood polygon source and calculating overlap...")
    flood_polygons = load_and_validate_flood_polygons()
    flood_union = flood_polygons.geometry.union_all()
    labelled = add_label_evidence(grid, flood_union, schedule)

    print("Joining approved time-valid SRTM static features...")
    static, static_sha256 = load_static_features()
    positive_samples, all_labelled = build_sample_frames(
        labelled,
        static,
        schedule,
        static_sha256,
    )

    label_audit = make_label_audit(all_labelled)
    feature_audit = make_feature_availability_audit(
        all_labelled,
        positive_samples,
        static_sha256,
        cutoff_time,
    )

    # Validate target states: no false negatives and no unknown rows in the
    # candidate training export.
    label_counts = {
        "positive_candidate_1": int(
            all_labelled["target_flood_72h"].eq(1).sum()
        ),
        "confirmed_negative_0": 0,
        "unknown": int(all_labelled["target_flood_72h"].isna().sum()),
    }
    if label_counts["positive_candidate_1"] != len(positive_samples):
        raise RuntimeError("Positive candidate count disagrees with sample table.")
    if label_counts["confirmed_negative_0"] != 0:
        raise RuntimeError("This evidence set must not create negative labels.")

    positive_class_counts = sorted(
        int(value)
        for value in positive_samples["target_flood_72h"].unique()
    )
    binary_fit_ready = positive_class_counts == [0, 1]

    OUTPUT_DIR_ABS = absolute(OUTPUT_DIR)
    OUTPUT_DIR_ABS.mkdir(parents=True, exist_ok=True)

    samples_gpkg_path = absolute(OUTPUTS["samples_gpkg"])
    samples_csv_path = absolute(OUTPUTS["samples_csv"])
    label_audit_path = absolute(OUTPUTS["label_audit"])
    feature_audit_path = absolute(OUTPUTS["feature_audit"])
    report_path = absolute(OUTPUTS["report"])

    # Remove the audit-only HydroRIVERS column before exporting predictors.
    # It remains available in feature_availability_audit.csv but is withheld
    # because strict-2018 source-vintage availability is not demonstrated.
    samples_for_export = positive_samples.drop(
        columns=["distance_to_hydrorivers_channel_m"]
    ).copy()

    # A GeoPackage is used instead of GeoParquet to avoid requiring the
    # optional pyarrow dependency; it preserves cell geometries and attributes.
    write_geopackage(samples_for_export, samples_gpkg_path)

    non_spatial_columns = [
        column for column in samples_for_export.columns
        if column != "geometry"
    ]
    samples_for_export[non_spatial_columns].to_csv(
        samples_csv_path,
        index=False,
        encoding="utf-8",
        quoting=csv.QUOTE_MINIMAL,
    )
    label_audit.to_csv(
        label_audit_path,
        index=False,
        encoding="utf-8",
        quoting=csv.QUOTE_MINIMAL,
    )
    feature_audit.to_csv(
        feature_audit_path,
        index=False,
        encoding="utf-8",
        quoting=csv.QUOTE_MINIMAL,
    )

    # Read the spatial output back and check the row count and essential fields.
    check = gpd.read_file(samples_gpkg_path, layer="training_samples")
    if len(check) != len(samples_for_export):
        raise RuntimeError(
            "GeoPackage read-back row count differs from the source sample table."
        )
    if check["sample_id"].duplicated().any():
        raise RuntimeError("GeoPackage contains duplicate sample_id values.")
    if not pd.to_numeric(check["target_flood_72h"], errors="coerce").eq(1).all():
        raise RuntimeError("GeoPackage contains a non-positive or unknown target.")
    if "distance_to_hydrorivers_channel_m" in check.columns:
        raise RuntimeError("Post-issue HydroRIVERS feature leaked into training samples.")

    # Validate that each SRTM source-availability timestamp precedes the cutoff.
    if parse_utc(SRTM_AVAILABLE_AT_UTC, "SRTM availability") > cutoff_time:
        raise RuntimeError("SRTM feature availability exceeds the feature cutoff.")

    threshold_counts = {
        f"positive_candidates_{int(threshold * 100)}pct": int(
            (all_labelled["flood_overlap_pct"] >= threshold * 100).sum()
        )
        for threshold in SENSITIVITY_THRESHOLDS
    }

    static_missingness = {
        feature: {
            "valid": int(positive_samples[feature].notna().sum()),
            "missing": int(positive_samples[feature].isna().sum()),
        }
        for feature in STATIC_PREDICTORS
    }

    report = {
        "task": "Phase 3 Task 7 — training sample construction",
        "status": "PARTIAL_NOT_FIT_READY" if not binary_fit_ready else "FIT_READY",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "repository_root": str(ROOT),
        "target": {
            "name": "flood_presence_at_72h",
            "horizon_hours": FORECAST_HORIZON_HOURS,
            "event_id": schedule["event_id"],
            "prediction_time_utc": schedule["prediction_time"],
            "prediction_time_status": schedule["prediction_time_status"],
            "feature_cutoff_time_utc": schedule["feature_cutoff_time"],
            "target_window_start_utc": schedule["target_window_start"],
            "target_window_end_utc": schedule["target_window_end"],
            "target_window_type": "single valid instant exactly 72 hours after hypothetical issue time",
            "target_source_id": schedule["target_source_id"],
            "target_source_feature_count": schedule["target_source_feature_count"],
            "target_source_link_status": schedule["target_source_link_status"],
            "positive_overlap_threshold": POSITIVE_OVERLAP_THRESHOLD,
            "threshold_status": "provisional; sensitivity counts are reported",
        },
        "schedule_decision": {
            "included_event_time_pairs": 1,
            "included_event_ids": [schedule["event_id"]],
            "excluded_2012": "Broad imagery period only; no exact target-valid timestamp.",
            "excluded_2022_2024_2025": "Documentary candidates lack local georeferenced cell-level flood extents and exact observation times.",
            "temporal_group_count": int(all_labelled["temporal_group_id"].nunique()),
            "temporal_holdout_warning": "Only one event/time group is supported; independent temporal validation cannot be performed from the current target evidence.",
        },
        "spatial_design": {
            "crs": CRS,
            "prediction_cell_size_m": 100,
            "candidate_cells_intersecting_validated_lga": int(len(all_labelled)),
            "cells_intersecting_event_analysis_aoi": int((all_labelled["event_aoi_cover_pct"] > 0).sum()),
            "spatial_block_size_m": SPATIAL_BLOCK_SIZE_M,
            "spatial_block_count": int(all_labelled["spatial_block_id"].nunique()),
            "stable_cell_ids_reused": True,
        },
        "labels": {
            **label_counts,
            "threshold_sensitivity": threshold_counts,
            "negative_label_rule": "No zero labels created: no complete verified assessed-not-flooded mask exists for the COSMO-SkyMed observation.",
            "unknown_labels_retained_in_label_audit_only": True,
            "unknown_labels_in_training_samples": 0,
            "synthetic_negatives_created": False,
            "class_balancing_applied": False,
            "positive_target_confidence": "moderate",
            "positive_labels_are_provisional_candidates": True,
        },
        "predictors": {
            "included_static_features": STATIC_PREDICTORS,
            "included_static_source": STATIC_SOURCE,
            "static_source_available_at_utc": SRTM_AVAILABLE_AT_UTC,
            "static_feature_file": str(PATHS["static_features"]),
            "static_feature_file_sha256": static_sha256,
            "feature_snapshot_id": f"SRTM_STATIC_{static_sha256[:16]}",
            "dynamic_predictors_included": [],
            "dynamic_predictor_exclusion_summary": "No dynamic predictor has a verified available_at timestamp at or before the hypothetical 2018-09-17 issue time. CHIRPS v3 RNL is retrospective; CHIRPS v2 preliminary remains unverified; GloFAS historical per-file availability is unverified; operational forecasts and reforecasts post-date the issue.",
            "excluded_hydrorivers_feature": "distance_to_hydrorivers_channel_m; strict 2018 availability is not demonstrated. HydroRIVERS v1.0 technical documentation is dated October 2019; the repository does not establish that this source vintage was available by the hypothetical issue time.",
            "feature_missingness_in_positive_candidate_samples": static_missingness,
            "missing_values_imputed": False,
            "per_sample_missingness_fields": ["predictor_missing_count", "predictor_missing_names"],
        },
        "fit_eligibility": {
            "binary_supervised_fit_ready": binary_fit_ready,
            "observed_label_classes": positive_class_counts,
            "reason_not_fit_ready": "Only provisional positive candidates are currently supported; no confirmed negatives are available. Do not fit a binary classifier or apply class balancing yet.",
        },
        "outputs": {
            key: str(value)
            for key, value in OUTPUTS.items()
        },
        "format_decision": "GeoPackage chosen as the geospatial sample format instead of GeoParquet to avoid an optional pyarrow dependency; a non-spatial CSV companion is also written.",
    }

    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print("\nTask 7 sample construction completed.")
    print(f"Candidate LGA cells: {len(all_labelled):,}")
    print(f"Provisional positive candidates: {len(positive_samples):,}")
    print(f"Confirmed negatives: {label_counts['confirmed_negative_0']:,}")
    print(f"Unknown labels: {label_counts['unknown']:,}")
    print(f"Dynamic predictors included: 0")
    print(f"Binary supervised fit ready: {binary_fit_ready}")
    print("\nOutputs:")
    for path in OUTPUTS.values():
        print(f"- {path.as_posix()}")
    print("\nNo unknown labels were exported to the positive-candidate sample table.")
    print("No negative labels were invented, and no class balancing was applied.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")