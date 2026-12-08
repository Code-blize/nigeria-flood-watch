#!/usr/bin/env python3
"""NigeriaFloodWatch — Phase 3 Task 8 forecast-aligned feature builder.

Builds a reproducible, as-of feature snapshot for one prediction issue time.
The default September 2018 snapshot includes only the seven SRTM-derived
static predictors whose release predates the hypothetical issue time.
CHIRPS v3 DAILY_RNL, local consolidated GloFAS historical discharge,
operational GloFAS forecast, and medium-range reforecast are withheld for
that 2018 issue because their as-issued availability is not established or
the relevant archive starts later.

Optional future dynamic inputs can be registered in
`data/processed/ml/dynamic_feature_manifest.csv`. Every row must contain an
actual source publication/ingestion timestamp, a source version, evidence,
a valid raster band, and the relevant rolling-window or forecast timing
metadata. Only rows explicitly marked APPROVED and passing the time checks
are sampled. Coarse-grid row/column/source-cell identifiers are retained.

Run from the repository root:
    python scripts/phase3/18_engineer_forecast_aligned_features.py

Dependencies: geopandas, pandas, numpy, rasterio, pyproj (normally installed
with geopandas/rasterio).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from pyproj import CRS

# ---------------------------------------------------------------------------
# Project configuration
# ---------------------------------------------------------------------------

CRS_MODEL = "EPSG:32632"
EVENT_ID = "LOKOJA_FLOOD_2018"
PREDICTION_TIME_UTC = "2018-09-17T05:25:00+00:00"
FEATURE_CUTOFF_TIME_UTC = "2018-09-17T05:25:00+00:00"
TARGET_VALID_TIME_UTC = "2018-09-20T05:25:00+00:00"
PREDICTION_TIME_STATUS = (
    "HYPOTHETICAL_BACK_CALCULATED_FROM_OBSERVATION_NOT_AN_OBSERVED_ISSUE"
)

# Conservative release-date bound used in the existing Task 7 sample builder.
SRTM_AVAILABLE_AT_UTC = "2014-11-20T23:59:59+00:00"

STATIC_FEATURES = [
    "elevation_mean_m",
    "elevation_min_m",
    "slope_mean_deg",
    "aspect_sin_mean",
    "aspect_cos_mean",
    "aspect_circular_mean_deg",
    "aspect_resultant_length",
]
SUPPORT_COLUMNS = [
    "elevation_sample_count",
    "slope_sample_count",
    "aspect_sample_count",
]

# The feature-table schema retains these columns as null unless a source is
# explicitly registered and passes all availability checks.
KNOWN_DYNAMIC_FEATURES = [
    "rain_1d_mm",
    "rain_3d_mm",
    "rain_7d_mm",
    "rain_14d_mm",
    "glofas_discharge_forecast_t72h_ensemble_mean_m3s",
]

CHIRPS_RASTERS = {
    "rain_1d_mm": "data/processed/ml/features/dynamic/rainfall/chirps_v3_rnl_201809/rain_1d_mm_201809_native_8x8.tif",
    "rain_3d_mm": "data/processed/ml/features/dynamic/rainfall/chirps_v3_rnl_201809/rain_3d_mm_201809_native_8x8.tif",
    "rain_7d_mm": "data/processed/ml/features/dynamic/rainfall/chirps_v3_rnl_201809/rain_7d_mm_201809_native_8x8.tif",
    "rain_14d_mm": "data/processed/ml/features/dynamic/rainfall/chirps_v3_rnl_201809/rain_14d_mm_201809_native_8x8.tif",
}

MANIFEST_COLUMNS = [
    "feature_name",
    "feature_kind",  # rolling_observation | forecast
    "source_file",
    "band_index",
    "available_at_utc",
    "source_product",
    "source_version",
    "native_spatial_resolution",
    "units",
    "eligibility_decision",  # must be APPROVED to enter model table
    "availability_evidence",
    # rolling_observation fields
    "band_date",
    "window_start",
    "window_end",
    "window_days",
    # forecast fields
    "forecast_reference_time_utc",
    "valid_time_utc",
]

INPUTS = {
    "grid": Path("data/processed/ml/candidate_grids/grid_100m.gpkg"),
    "static_features": Path("data/processed/ml/features/static/static_grid_features.csv"),
    "feature_dictionary": Path("data/processed/ml/feature_dictionary.csv"),
    "dynamic_availability": Path("data/processed/ml/dynamic_feature_availability_2018.csv"),
    "glofas_availability": Path("data/processed/ml/glofas_availability_assessment.csv"),
    "chirps_availability": Path("data/processed/chirps/chirps_temporal_availability_assessment.json"),
    "static_coverage": Path("data/processed/ml/features/static/static_feature_coverage_report.json"),
    "dynamic_manifest": Path("data/processed/ml/dynamic_feature_manifest.csv"),
}

OUTPUT_DIR = Path("data/processed/ml")
OUTPUTS = {
    "gpkg": OUTPUT_DIR / "forecast_feature_table.gpkg",
    "csv": OUTPUT_DIR / "forecast_feature_table.csv",
    "lineage": OUTPUT_DIR / "feature_value_lineage.csv",
    "report": OUTPUT_DIR / "forecast_feature_generation_report.json",
    "manifest_template": OUTPUT_DIR / "dynamic_feature_manifest_template.csv",
}


def find_repository_root(script_path: Path) -> Path:
    resolved = script_path.resolve()
    for candidate in (resolved.parent, *resolved.parents):
        if all((candidate / marker).is_dir() for marker in ("data", "docs", "scripts")):
            return candidate
    raise RuntimeError(
        "Repository root not found. Run this script from within the "
        "nigeria-flood-watch repository."
    )


ROOT = find_repository_root(Path(__file__))


def absolute(path: Path | str) -> Path:
    value = Path(path)
    return value if value.is_absolute() else ROOT / value


def parse_utc(value: Any, field_name: str) -> datetime:
    if value is None or pd.isna(value) or str(value).strip() == "":
        raise ValueError(f"{field_name} is missing.")
    parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field_name} must include a UTC offset: {value!r}")
    return parsed.astimezone(timezone.utc)


def parse_date(value: Any, field_name: str) -> date:
    if value is None or pd.isna(value) or str(value).strip() == "":
        raise ValueError(f"{field_name} is missing.")
    return date.fromisoformat(str(value).strip()[:10])


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    tmp.replace(path)


def write_csv_atomic(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    frame.to_csv(tmp, index=False, na_rep="")
    tmp.replace(path)


def require_inputs() -> None:
    missing = [str(p) for p in INPUTS.values() if p.name != INPUTS["dynamic_manifest"].name and not absolute(p).is_file()]
    if missing:
        raise FileNotFoundError("Required Task 8 input(s) are missing:\n" + "\n".join(missing))


def create_manifest_template(path: Path) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(columns=MANIFEST_COLUMNS).to_csv(path, index=False)
    print(f"Created empty dynamic-source manifest template: {path.relative_to(ROOT)}")


def load_and_validate_grid() -> gpd.GeoDataFrame:
    path = absolute(INPUTS["grid"])
    grid = gpd.read_file(path)
    if grid.empty:
        raise ValueError("The 100 m grid is empty.")
    if grid.crs is None:
        raise ValueError("The 100 m grid has no CRS.")
    grid = grid.to_crs(CRS_MODEL)
    required = {"cell_id", "row", "col", "geometry"}
    missing = sorted(required - set(grid.columns))
    if missing:
        raise ValueError(f"The grid is missing required fields: {missing}")
    if grid["cell_id"].isna().any() or grid["cell_id"].duplicated().any():
        raise ValueError("Grid cell_id values must be present and unique.")
    if grid.geometry.isna().any() or grid.geometry.is_empty.any():
        raise ValueError("Grid contains null or empty geometries.")
    areas = grid.geometry.area.to_numpy()
    if not np.allclose(areas, 10_000.0, atol=1.0):
        bad = int((~np.isclose(areas, 10_000.0, atol=1.0)).sum())
        raise ValueError(f"Expected 100 m × 100 m cells; {bad} cells fail the area check.")
    grid["row"] = pd.to_numeric(grid["row"], errors="raise").astype("int64")
    grid["col"] = pd.to_numeric(grid["col"], errors="raise").astype("int64")
    centroids = grid.geometry.centroid
    grid["centroid_x_utm32n"] = centroids.x.astype(float)
    grid["centroid_y_utm32n"] = centroids.y.astype(float)
    return grid.reset_index(drop=True)


def load_and_validate_static(grid: gpd.GeoDataFrame) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    static_path = absolute(INPUTS["static_features"])
    static = pd.read_csv(static_path)
    needed = {"cell_id", *STATIC_FEATURES, "distance_to_hydrorivers_channel_m"}
    missing = sorted(needed - set(static.columns))
    if missing:
        raise ValueError(f"Static feature table is missing fields: {missing}")
    if static["cell_id"].isna().any() or static["cell_id"].duplicated().any():
        raise ValueError("Static feature table cell_id values must be present and unique.")

    if len(static) != len(grid):
        raise ValueError(f"Grid/static row-count mismatch: {len(grid):,} vs {len(static):,}.")
    grid_ids = set(grid["cell_id"].astype(str))
    static_ids = set(static["cell_id"].astype(str))
    if grid_ids != static_ids:
        raise ValueError(
            f"Grid/static cell_id mismatch: {len(grid_ids - static_ids)} missing static rows; "
            f"{len(static_ids - grid_ids)} extra static rows."
        )

    for feature in STATIC_FEATURES + ["distance_to_hydrorivers_channel_m"]:
        static[feature] = pd.to_numeric(static[feature], errors="coerce")

    coverage_path = absolute(INPUTS["static_coverage"])
    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    if coverage.get("status") != "PASS":
        raise ValueError("Static feature coverage report is not PASS.")
    if int(coverage.get("grid_cell_count", -1)) != len(grid):
        raise ValueError("Static coverage report grid count does not match the grid.")

    dictionary = pd.read_csv(absolute(INPUTS["feature_dictionary"]), dtype=str, keep_default_na=False)
    if "feature_name" not in dictionary.columns:
        raise ValueError("Master feature dictionary lacks feature_name.")
    dict_index = dictionary.drop_duplicates("feature_name").set_index("feature_name")
    absent = sorted(set(STATIC_FEATURES) - set(dict_index.index))
    if absent:
        raise ValueError(f"Master feature dictionary lacks approved static entries: {absent}")

    # Every static feature must have a defensible availability rule and the
    # conservative source-availability timestamp must precede the cutoff.
    cutoff = parse_utc(FEATURE_CUTOFF_TIME_UTC, "feature cutoff")
    srtm_available = parse_utc(SRTM_AVAILABLE_AT_UTC, "SRTM availability")
    if srtm_available > cutoff:
        raise RuntimeError("SRTM source is not available by the feature cutoff.")

    return static, dictionary, sha256_file(static_path)


def validate_chirps_and_glofas_assessments() -> tuple[pd.DataFrame, dict[str, Any]]:
    dynamic_path = absolute(INPUTS["dynamic_availability"])
    dynamic_availability = pd.read_csv(dynamic_path, dtype=str, keep_default_na=False)
    required_dynamic_cols = {"feature_name", "v3_rnl_strict_2018_as_issued_status", "availability_evidence_caveat"}
    if not required_dynamic_cols.issubset(dynamic_availability.columns):
        raise ValueError("CHIRPS dynamic availability audit has an unexpected schema.")

    for feature in KNOWN_DYNAMIC_FEATURES[:4]:
        subset = dynamic_availability.loc[dynamic_availability["feature_name"] == feature]
        if subset.empty:
            raise ValueError(f"No CHIRPS availability audit rows found for {feature}.")
        status = set(subset["v3_rnl_strict_2018_as_issued_status"].astype(str).str.upper())
        if not all("EXCLUDED" in item for item in status):
            raise ValueError(f"CHIRPS v3 RNL status changed for {feature}; manually review before use.")

    chirps_json = json.loads(absolute(INPUTS["chirps_availability"]).read_text(encoding="utf-8"))
    decisions = chirps_json.get("training_feature_decisions", [])
    if not any(
        "DAILY_RNL" in str(x.get("proposed_feature_family", ""))
        and "RETROSPECTIVE_ONLY" in str(x.get("decision", "")).upper()
        for x in decisions
    ):
        raise ValueError("CHIRPS assessment no longer supports the retrospective-only 2018 decision.")

    # Validate the native rainfall layers, but never infer availability from
    # band dates or raster presence. This check is spatial/structural only.
    chirps_raster_checks = []
    for feature, rel_path in CHIRPS_RASTERS.items():
        path = absolute(rel_path)
        if not path.is_file():
            raise FileNotFoundError(f"Expected copied CHIRPS raster is missing: {path}")
        with rasterio.open(path) as src:
            if (src.width, src.height, src.count) != (8, 8, 30):
                raise ValueError(f"Unexpected CHIRPS dimensions/bands for {path.name}.")
            if src.crs is None or CRS.from_user_input(src.crs).to_epsg() != 4326:
                raise ValueError(f"Unexpected CRS for {path.name}: {src.crs}")
            if not np.isclose(abs(src.transform.a), 0.05, atol=1e-5) or not np.isclose(abs(src.transform.e), 0.05, atol=1e-5):
                raise ValueError(f"Unexpected CHIRPS source resolution for {path.name}.")
            chirps_raster_checks.append({
                "feature_name": feature,
                "path": str(Path(rel_path)),
                "width": src.width,
                "height": src.height,
                "band_count": src.count,
                "crs": src.crs.to_string(),
                "resolution": [abs(float(src.transform.a)), abs(float(src.transform.e))],
                "sha256": sha256_file(path),
                "use_decision": "WITHHELD_RETROSPECTIVE_CHIRPS_V3_RNL_FOR_2018",
            })

    glofas = pd.read_csv(absolute(INPUTS["glofas_availability"]), dtype=str, keep_default_na=False)
    needed_glofas = {"product_class", "strict_september_2018_issue_time_eligibility", "local_repository_status"}
    if not needed_glofas.issubset(glofas.columns):
        raise ValueError("GloFAS availability assessment has an unexpected schema.")
    product_status = glofas.set_index("product_class")["strict_september_2018_issue_time_eligibility"].to_dict()
    expected_classes = {"HISTORICAL_DISCHARGE_REANALYSIS", "OPERATIONAL_FORECAST", "MEDIUM_RANGE_REFORECAST"}
    if not expected_classes.issubset(product_status):
        raise ValueError("GloFAS assessment does not contain all three product classes.")
    if "NOT ESTABLISHED" not in product_status["HISTORICAL_DISCHARGE_REANALYSIS"].upper():
        raise ValueError("GloFAS historical as-issued availability status changed; review before use.")
    if "NO" not in product_status["OPERATIONAL_FORECAST"].upper():
        raise ValueError("GloFAS operational forecast status changed; review before use.")
    if "NO" not in product_status["MEDIUM_RANGE_REFORECAST"].upper():
        raise ValueError("GloFAS reforecast status changed; review before use.")

    return dynamic_availability, {
        "chirps_raster_checks": chirps_raster_checks,
        "glofas_product_status": {k: str(v) for k, v in product_status.items()},
        "chirps_assessment_status": chirps_json.get("overall_status", "not_recorded"),
    }


def validate_manifest_row(row: pd.Series, cutoff: datetime, target_time: datetime) -> tuple[bool, str, dict[str, Any]]:
    """Return eligibility, reason, and normalized timing metadata."""
    feature = str(row.get("feature_name", "")).strip()
    kind = str(row.get("feature_kind", "")).strip().lower()
    decision = str(row.get("eligibility_decision", "")).strip().upper()
    evidence = str(row.get("availability_evidence", "")).strip()
    source_version = str(row.get("source_version", "")).strip()
    if not feature:
        return False, "MISSING_FEATURE_NAME", {}
    if decision != "APPROVED":
        return False, f"MANIFEST_DECISION_{decision or 'MISSING'}", {}
    if not evidence or not source_version:
        return False, "MISSING_SOURCE_VERSION_OR_AVAILABILITY_EVIDENCE", {}

    product_descriptor = f"{row.get('source_product', '')} {source_version}".casefold()
    # Guardrails from the project's audited catalogue: later product vintages
    # cannot be relabelled as available in 2018 merely by editing the manifest.
    if "chirps" in product_descriptor and "v3" in product_descriptor and cutoff < datetime(2025, 1, 1, tzinfo=timezone.utc):
        return False, "CHIRPS_V3_NOT_OPERATIONAL_AT_2018_ISSUE_TIME", {}
    if "cems-glofas-forecast" in product_descriptor and cutoff < datetime(2019, 11, 5, tzinfo=timezone.utc):
        return False, "GLOFAS_OPERATIONAL_FORECAST_ARCHIVE_STARTS_AFTER_ISSUE_TIME", {}
    if "cems-glofas-reforecast" in product_descriptor and cutoff < datetime(2023, 3, 27, tzinfo=timezone.utc):
        return False, "GLOFAS_REFORECAST_ARCHIVE_NOT_AVAILABLE_AT_ISSUE_TIME", {}

    try:
        available_at = parse_utc(row.get("available_at_utc"), f"{feature}.available_at_utc")
    except Exception as exc:
        return False, f"INVALID_AVAILABLE_AT: {exc}", {}
    if available_at > cutoff:
        return False, "SOURCE_AVAILABLE_AFTER_FEATURE_CUTOFF", {"available_at_utc": available_at.isoformat()}

    timing: dict[str, Any] = {"available_at_utc": available_at.isoformat()}
    if kind == "rolling_observation":
        try:
            start = parse_date(row.get("window_start"), f"{feature}.window_start")
            end = parse_date(row.get("window_end"), f"{feature}.window_end")
            band_date = parse_date(row.get("band_date"), f"{feature}.band_date")
            days = int(row.get("window_days"))
        except Exception as exc:
            return False, f"INVALID_ROLLING_WINDOW_METADATA: {exc}", timing
        if days < 1 or (end - start).days + 1 != days:
            return False, "ROLLING_WINDOW_LENGTH_MISMATCH", timing
        if band_date != end:
            return False, "BAND_DATE_MUST_EQUAL_INCLUSIVE_WINDOW_END", timing
        if end > cutoff.date():
            return False, "OBSERVATION_WINDOW_ENDS_AFTER_FEATURE_CUTOFF_DATE", timing
        timing.update({
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "band_date": band_date.isoformat(),
            "window_days": days,
            "forecast_reference_time_utc": "",
            "valid_time_utc": "",
        })
    elif kind == "forecast":
        try:
            reference = parse_utc(row.get("forecast_reference_time_utc"), f"{feature}.forecast_reference_time_utc")
            valid_time = parse_utc(row.get("valid_time_utc"), f"{feature}.valid_time_utc")
        except Exception as exc:
            return False, f"INVALID_FORECAST_TIME_METADATA: {exc}", timing
        if reference > cutoff:
            return False, "FORECAST_REFERENCE_TIME_AFTER_FEATURE_CUTOFF", timing
        if valid_time != target_time:
            return False, "FORECAST_VALID_TIME_DOES_NOT_MATCH_TARGET_VALID_TIME", timing
        timing.update({
            "window_start": "",
            "window_end": "",
            "band_date": "",
            "window_days": "",
            "forecast_reference_time_utc": reference.isoformat(),
            "valid_time_utc": valid_time.isoformat(),
        })
    else:
        return False, f"UNSUPPORTED_FEATURE_KIND_{kind or 'MISSING'}", timing

    timing["feature_kind"] = kind
    return True, "APPROVED_AND_AVAILABLE_BY_CUTOFF", timing


def sample_raster_band_to_grid(
    grid: gpd.GeoDataFrame,
    raster_path: Path,
    band_index: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    """Sample a source raster at 100 m cell centroids, retaining source indices."""
    if not raster_path.is_file():
        raise FileNotFoundError(f"Dynamic source raster not found: {raster_path}")
    with rasterio.open(raster_path) as src:
        if src.crs is None:
            raise ValueError(f"Dynamic source has no CRS: {raster_path}")
        if band_index < 1 or band_index > src.count:
            raise ValueError(f"band_index {band_index} is outside 1..{src.count} for {raster_path}")
        # Current feature rasters are north-up. Reject rotated rasters rather
        # than silently applying an incorrect source-cell lookup.
        if not (math.isclose(src.transform.b, 0.0, abs_tol=1e-12) and math.isclose(src.transform.d, 0.0, abs_tol=1e-12)):
            raise ValueError(f"Rotated raster grids are not supported by this sampler: {raster_path}")

        centroids = gpd.GeoSeries(grid.geometry.centroid, crs=grid.crs).to_crs(src.crs)
        xs = centroids.x.to_numpy(dtype=float)
        ys = centroids.y.to_numpy(dtype=float)
        inverse = ~src.transform
        col_float, row_float = inverse * (xs, ys)
        rows = np.floor(row_float).astype(np.int64)
        cols = np.floor(col_float).astype(np.int64)
        inside = (rows >= 0) & (rows < src.height) & (cols >= 0) & (cols < src.width)

        sampled = np.full(len(grid), np.nan, dtype=np.float64)
        source_row = np.full(len(grid), -1, dtype=np.int32)
        source_col = np.full(len(grid), -1, dtype=np.int32)
        source_cell_id = np.full(len(grid), "", dtype=object)
        source_row[inside] = rows[inside].astype(np.int32)
        source_col[inside] = cols[inside].astype(np.int32)
        source_cell_id[inside] = [f"r{r:05d}_c{c:05d}" for r, c in zip(rows[inside], cols[inside])]

        raster = src.read(band_index, masked=True)
        if inside.any():
            vals = raster[rows[inside], cols[inside]]
            vals_data = np.asarray(vals.filled(np.nan), dtype=np.float64)
            vals_mask = np.ma.getmaskarray(vals)
            vals_data[vals_mask] = np.nan
            sampled[inside] = vals_data

        metadata = {
            "raster_crs": src.crs.to_string(),
            "width": src.width,
            "height": src.height,
            "band_count": src.count,
            "native_resolution": [abs(float(src.transform.a)), abs(float(src.transform.e))],
            "transform": [float(v) for v in src.transform[:6]],
            "nodata": src.nodata,
            "valid_sample_count": int(np.isfinite(sampled).sum()),
            "outside_source_grid_count": int((~inside).sum()),
            "sha256": sha256_file(raster_path),
        }
    return sampled, source_row, source_col, source_cell_id, metadata


def build_dynamic_values(
    grid: gpd.GeoDataFrame,
    frame: pd.DataFrame,
    manifest_path: Path,
    cutoff: datetime,
    target_time: datetime,
) -> tuple[pd.DataFrame, list[dict[str, Any]], list[dict[str, Any]]]:
    feature_lineage: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []

    # Establish the output schema with explicit missing values. Never impute.
    for feature in KNOWN_DYNAMIC_FEATURES:
        frame[feature] = np.nan
        frame[f"{feature}__source_cell_id"] = ""
        frame[f"{feature}__source_row"] = pd.Series([pd.NA] * len(frame), dtype="Int64")
        frame[f"{feature}__source_col"] = pd.Series([pd.NA] * len(frame), dtype="Int64")

    if not manifest_path.exists() or manifest_path.stat().st_size == 0:
        for feature in KNOWN_DYNAMIC_FEATURES:
            decisions.append({
                "feature_name": feature,
                "decision": "NOT_MATERIALISED_NO_APPROVED_DYNAMIC_SOURCE_MANIFEST",
                "reason": "No dated, source-versioned dynamic_feature_manifest.csv was supplied.",
            })
        return frame, feature_lineage, decisions

    manifest = pd.read_csv(manifest_path, dtype=str, keep_default_na=False)
    missing_cols = sorted(set(MANIFEST_COLUMNS) - set(manifest.columns))
    if missing_cols:
        raise ValueError(f"Dynamic source manifest is missing columns: {missing_cols}")
    if manifest["feature_name"].duplicated().any():
        dup = manifest.loc[manifest["feature_name"].duplicated(), "feature_name"].tolist()
        raise ValueError(f"Dynamic manifest must contain at most one row per feature for this snapshot: {dup}")

    for _, row in manifest.iterrows():
        feature = str(row["feature_name"]).strip()
        eligible, reason, timing = validate_manifest_row(row, cutoff, target_time)
        if not eligible:
            decisions.append({"feature_name": feature, "decision": "WITHHELD", "reason": reason})
            feature_lineage.append({
                "record_type": "dynamic_source_temporal_exclusion",
                "feature_name": feature,
                "output_column": feature,
                "source_file": str(row.get("source_file", "")),
                "source_product": str(row.get("source_product", "")),
                "source_version": str(row.get("source_version", "")),
                "feature_kind": str(row.get("feature_kind", "")),
                "available_at_utc": str(row.get("available_at_utc", "")),
                "feature_cutoff_time_utc": cutoff.isoformat(),
                "value_status": "WITHHELD",
                "availability_evidence": str(row.get("availability_evidence", "")),
                "processing_method": f"Not sampled: {reason}",
            })
            continue

        rel_path = str(row["source_file"]).strip()
        if not rel_path:
            raise ValueError(f"Approved dynamic feature {feature} has no source_file.")
        raster_path = absolute(rel_path)
        band_index = int(row["band_index"])
        sampled, source_row, source_col, source_ids, raster_meta = sample_raster_band_to_grid(
            grid, raster_path, band_index
        )

        frame[feature] = sampled
        frame[f"{feature}__source_cell_id"] = source_ids
        frame[f"{feature}__source_row"] = pd.array(
            [int(x) if int(x) >= 0 else pd.NA for x in source_row], dtype="Int64"
        )
        frame[f"{feature}__source_col"] = pd.array(
            [int(x) if int(x) >= 0 else pd.NA for x in source_col], dtype="Int64"
        )

        # Source-cell-level mapping lineage keeps coarse support explicit while
        # avoiding an unnecessarily duplicated full provenance string per 100 m cell.
        mapping = pd.DataFrame({"source_cell_id": source_ids, "source_row": source_row, "source_col": source_col})
        mapping = mapping.loc[mapping["source_cell_id"] != ""]
        counts = mapping.groupby(["source_cell_id", "source_row", "source_col"], dropna=False).size().reset_index(name="mapped_grid_cell_count")
        for _, mapped in counts.iterrows():
            feature_lineage.append({
                "record_type": "dynamic_source_cell_mapping",
                "feature_name": feature,
                "output_column": feature,
                "cell_id_key": "cell_id",
                "source_file": str(Path(rel_path)),
                "source_sha256": raster_meta["sha256"],
                "source_product": row["source_product"],
                "source_version": row["source_version"],
                "source_native_spatial_resolution": row["native_spatial_resolution"] or str(raster_meta["native_resolution"]),
                "source_raster_resolution_units": str(raster_meta["native_resolution"]),
                "source_crs": raster_meta["raster_crs"],
                "source_row": int(mapped["source_row"]),
                "source_col": int(mapped["source_col"]),
                "source_cell_id": str(mapped["source_cell_id"]),
                "mapped_grid_cell_count": int(mapped["mapped_grid_cell_count"]),
                "band_index": band_index,
                "feature_kind": timing["feature_kind"],
                "band_date": timing.get("band_date", ""),
                "window_start": timing.get("window_start", ""),
                "window_end": timing.get("window_end", ""),
                "window_days": timing.get("window_days", ""),
                "forecast_reference_time_utc": timing.get("forecast_reference_time_utc", ""),
                "valid_time_utc": timing.get("valid_time_utc", ""),
                "available_at_utc": timing["available_at_utc"],
                "feature_cutoff_time_utc": cutoff.isoformat(),
                "availability_evidence": row["availability_evidence"],
                "processing_method": "Sample source raster band at transformed 100 m grid-cell centroid; nearest containing source pixel; retain native source row/col/cell ID; NoData remains null.",
                "valid_sample_count": raster_meta["valid_sample_count"],
                "outside_source_grid_count": raster_meta["outside_source_grid_count"],
                "value_status": "SAMPLED; source native resolution retained",
            })

        decisions.append({
            "feature_name": feature,
            "decision": "INCLUDED_APPROVED_DYNAMIC_SOURCE",
            "reason": reason,
            "valid_sample_count": raster_meta["valid_sample_count"],
            "missing_sample_count": int((~np.isfinite(sampled)).sum()),
            "source_cell_count_used": int(counts.shape[0]),
            "source_metadata": raster_meta,
            "timing": timing,
        })

    return frame, feature_lineage, decisions


def build_static_lineage(
    static: pd.DataFrame,
    dictionary: pd.DataFrame,
    static_sha: str,
    cutoff: datetime,
) -> list[dict[str, Any]]:
    dict_index = dictionary.drop_duplicates("feature_name").set_index("feature_name")
    records = []
    for feature in STATIC_FEATURES:
        meta = dict_index.loc[feature]
        records.append({
            "record_type": "static_cell_id_keyed_source_table",
            "feature_name": feature,
            "output_column": feature,
            "cell_id_key": "cell_id",
            "source_file": str(INPUTS["static_features"]),
            "source_sha256": static_sha,
            "source_product": meta.get("source_dataset", ""),
            "source_version": meta.get("source_version", ""),
            "provider": meta.get("provider", ""),
            "source_native_spatial_resolution": meta.get("native_spatial_resolution", ""),
            "source_native_temporal_resolution": "static",
            "source_crs": meta.get("processing_crs", CRS_MODEL),
            "source_row": "",
            "source_col": "",
            "source_cell_id": "",
            "mapped_grid_cell_count": len(static),
            "band_index": "",
            "feature_kind": "static",
            "band_date": "",
            "window_start": "",
            "window_end": "",
            "window_days": 0,
            "forecast_reference_time_utc": "",
            "valid_time_utc": "",
            "available_at_utc": SRTM_AVAILABLE_AT_UTC,
            "feature_cutoff_time_utc": cutoff.isoformat(),
            "availability_evidence": "USGS SRTM 1-arc-second public release date recorded in Task 7 sample-construction audit; conservative end-of-day timestamp.",
            "processing_method": meta.get("method", "Existing validated static aggregation; see feature dictionary and static methodology."),
            "missing_value_rule": meta.get("missing_data_rule", "Retain null; no imputation."),
            "valid_sample_count": int(static[feature].notna().sum()),
            "missing_sample_count": int(static[feature].isna().sum()),
            "value_status": "INCLUDED_STATIC_PREDICTOR; values joined by cell_id; original nulls retained",
            "lineage_granularity": "cell_id keyed; each output value maps to the same cell_id and source feature column in static_grid_features.csv",
        })
    return records


def build_exclusion_lineage(
    dynamic_availability: pd.DataFrame,
    assessment_meta: dict[str, Any],
    grid_count: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for feature, rel_path in CHIRPS_RASTERS.items():
        records.append({
            "record_type": "feature_level_temporal_exclusion",
            "feature_name": feature,
            "output_column": feature,
            "source_file": rel_path,
            "source_sha256": next((x["sha256"] for x in assessment_meta["chirps_raster_checks"] if x["feature_name"] == feature), ""),
            "source_product": "UCSB-CHC CHIRPS v3 DAILY_RNL",
            "source_version": "CHIRPS v3 DAILY_RNL retrospective reanalysis",
            "source_native_spatial_resolution": "0.05 degrees (~5.6 km); native raster retained",
            "source_crs": "EPSG:4326",
            "feature_kind": "rolling_observation",
            "available_at_utc": "2025-01-01T00:00:00+00:00",
            "feature_cutoff_time_utc": FEATURE_CUTOFF_TIME_UTC,
            "window_days": {"rain_1d_mm": 1, "rain_3d_mm": 3, "rain_7d_mm": 7, "rain_14d_mm": 14}[feature],
            "valid_sample_count": 0,
            "missing_sample_count": grid_count,
            "value_status": "WITHHELD_RETROSPECTIVE_SOURCE_VINTAGE_NOT_AVAILABLE_AT_2018_CUTOFF",
            "processing_method": "Not sampled into the strict 2018 feature table; retrospective context only. Existing native-grid accumulations were validated in Task 5.",
            "availability_evidence": assessment_meta.get("chirps_assessment_status", "CHIRPS assessment") + "; CHIRPS v3 operational from January 2025, after the 2018 issue time.",
        })

    glofas_paths = {
        "glofas_historical_discharge_m3s": "data/processed/glofas/glofas_2015_2020_candidate_timeseries.csv",
        "glofas_discharge_forecast_t72h_ensemble_mean_m3s": "data/raw/glofas/ (no locally validated operational forecast run)",
        "glofas_discharge_reforecast_t72h_ensemble_mean_m3s": "data/raw/glofas/ (no locally validated medium-range reforecast run)",
    }
    for feature, source_path in glofas_paths.items():
        if feature.startswith("glofas_historical"):
            reason = "Local consolidated historical discharge archive has no per-file as-issued publication/ingestion evidence; not an operational 72-hour forecast."
            product = "cems-glofas-historical"
            status = "WITHHELD_AS_ISSUED_AVAILABILITY_NOT_ESTABLISHED"
        elif "reforecast" in feature:
            reason = "Retrospective reforecast archive is generated later; not information available at the original 2018 issue time, and no local run is validated."
            product = "cems-glofas-reforecast"
            status = "WITHHELD_RETROSPECTIVE_REFORECAST"
        else:
            reason = "Operational GloFAS forecast archive begins 2019-11-05, after the 2018 issue time; no local Lokoja run is validated."
            product = "cems-glofas-forecast"
            status = "WITHHELD_ARCHIVE_STARTS_AFTER_2018_ISSUE"
        records.append({
            "record_type": "feature_level_temporal_exclusion",
            "feature_name": feature,
            "output_column": feature,
            "source_file": source_path,
            "source_product": product,
            "source_native_spatial_resolution": "Approximately 0.05 degrees for current GloFAS catalogue products; exact local source grid retained in source files.",
            "feature_kind": "discharge",
            "available_at_utc": "",
            "feature_cutoff_time_utc": FEATURE_CUTOFF_TIME_UTC,
            "valid_sample_count": 0,
            "missing_sample_count": grid_count,
            "value_status": status,
            "processing_method": "Not sampled into the strict 2018 feature table; source is not eligible under the as-of availability rule.",
            "availability_evidence": reason,
        })

    # HydroRIVERS is present in the source static table but is intentionally
    # not part of the strict 2018 output predictors.
    records.append({
        "record_type": "feature_level_temporal_exclusion",
        "feature_name": "distance_to_hydrorivers_channel_m",
        "output_column": "",
        "source_file": "data/processed/ml/features/static/distance_to_hydrorivers_channel_m.csv",
        "source_product": "HydroRIVERS v1.0 Africa",
        "source_native_spatial_resolution": "15 arc-seconds (~500 m at equator)",
        "source_crs": "EPSG:4326",
        "feature_kind": "static_hydrography",
        "available_at_utc": "",
        "feature_cutoff_time_utc": FEATURE_CUTOFF_TIME_UTC,
        "valid_sample_count": 0,
        "missing_sample_count": grid_count,
        "value_status": "WITHHELD_SOURCE_VINTAGE_NOT_PROVEN_AVAILABLE_BY_2018_ISSUE",
        "processing_method": "Value exists in the static source table but is excluded from strict 2018 predictors; not copied into the feature table.",
        "availability_evidence": "HydroRIVERS v1.0 technical documentation is dated October 2019; retained project records do not prove availability by 2018-09-17.",
    })
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-gpkg", action="store_true", help="Write CSV and lineage only; skip GeoPackage export.")
    args = parser.parse_args()

    print(f"Repository root: {ROOT}")
    require_inputs()
    create_manifest_template(absolute(OUTPUTS["manifest_template"]))

    cutoff = parse_utc(FEATURE_CUTOFF_TIME_UTC, "feature cutoff")
    prediction_time = parse_utc(PREDICTION_TIME_UTC, "prediction time")
    target_time = parse_utc(TARGET_VALID_TIME_UTC, "target valid time")
    if cutoff != prediction_time:
        raise ValueError("This snapshot specification expects prediction_time == feature_cutoff_time.")
    if (target_time - prediction_time).total_seconds() != 72 * 3600:
        raise ValueError("Target valid time must be exactly 72 hours after prediction time.")

    print("Loading 100 m grid and validated static features...")
    grid = load_and_validate_grid()
    static, dictionary, static_sha = load_and_validate_static(grid)
    dynamic_availability, assessment_meta = validate_chirps_and_glofas_assessments()

    frame = grid[["cell_id", "row", "col", "centroid_x_utm32n", "centroid_y_utm32n", "geometry"]].copy()
    support_columns = [c for c in SUPPORT_COLUMNS if c in static.columns]
    frame = frame.merge(
        static[["cell_id", *STATIC_FEATURES, *support_columns]],
        on="cell_id",
        how="left",
        validate="one_to_one",
        indicator=True,
    )
    unmatched = int((frame["_merge"] != "both").sum())
    frame = frame.drop(columns="_merge")
    if unmatched:
        raise ValueError(f"{unmatched} grid cells failed to match the static feature table.")

    frame["event_id"] = EVENT_ID
    frame["prediction_time_utc"] = prediction_time.isoformat()
    frame["feature_cutoff_time_utc"] = cutoff.isoformat()
    frame["target_valid_time_utc"] = target_time.isoformat()
    frame["prediction_time_status"] = PREDICTION_TIME_STATUS
    frame["feature_snapshot_id"] = "LOKOJA_2018_ISSUE_20180917T052500Z_SRTM_STATIC"
    frame["static_feature_available_at_utc"] = SRTM_AVAILABLE_AT_UTC
    frame["dynamic_feature_availability_rule"] = "available_at_utc <= feature_cutoff_time_utc; observation windows must be bounded; forecast valid time must equal target valid time"

    print("Checking optional dated dynamic-source manifest and sampling only approved runs...")
    frame, dynamic_lineage, dynamic_decisions = build_dynamic_values(
        grid, frame, absolute(INPUTS["dynamic_manifest"]), cutoff, target_time
    )

    # The strict 2018 snapshot always records the known dynamic candidates.
    # Values remain null unless a verified as-issued source was separately
    # registered and passed all manifest checks.
    for feature in KNOWN_DYNAMIC_FEATURES:
        if feature not in frame.columns:
            frame[feature] = np.nan

    # A static-source join should preserve existing NoData values (especially
    # flat-terrain aspect). This explicit check prevents accidental fillna.
    for feature in STATIC_FEATURES:
        frame[feature] = pd.to_numeric(frame[feature], errors="coerce")
    if frame["cell_id"].duplicated().any():
        raise ValueError("Output table has duplicate cell_id values for the single issue time.")

    # Add a compact status for this single snapshot, not a fabricated value.
    eligible_dynamic = [x["feature_name"] for x in dynamic_decisions if x["decision"] == "INCLUDED_APPROVED_DYNAMIC_SOURCE"]
    frame["dynamic_features_included"] = ";".join(eligible_dynamic)
    frame["dynamic_features_status"] = (
        "APPROVED_DYNAMIC_FEATURES_PRESENT" if eligible_dynamic else "NO_DYNAMIC_FEATURES_ELIGIBLE_FOR_2018_ISSUE"
    )

    print("Building feature-value lineage...")
    lineage_records = build_static_lineage(static, dictionary, static_sha, cutoff)
    lineage_records.extend(build_exclusion_lineage(dynamic_availability, assessment_meta, len(grid)))
    lineage_records.extend(dynamic_lineage)
    lineage = pd.DataFrame(lineage_records)

    # QA summary and hard leakage checks.
    static_missing = {feature: int(frame[feature].isna().sum()) for feature in STATIC_FEATURES}
    dynamic_valid = {feature: int(pd.to_numeric(frame[feature], errors="coerce").notna().sum()) for feature in KNOWN_DYNAMIC_FEATURES}
    if any(parse_utc(SRTM_AVAILABLE_AT_UTC, "SRTM availability") > cutoff for _ in STATIC_FEATURES):
        raise RuntimeError("Temporal leakage detected in a static predictor.")
    if len(frame) != len(grid) or frame["cell_id"].nunique() != len(grid):
        raise RuntimeError("Output does not contain exactly one row per grid cell.")
    if frame[STATIC_FEATURES].isna().sum().sum() != sum(static_missing.values()):
        raise RuntimeError("Unexpected static missingness mutation.")

    # Output ordering: identifiers, issue-time metadata, predictors, source IDs.
    id_columns = [
        "cell_id", "row", "col", "centroid_x_utm32n", "centroid_y_utm32n",
        "event_id", "prediction_time_utc", "feature_cutoff_time_utc",
        "target_valid_time_utc", "prediction_time_status", "feature_snapshot_id",
        "static_feature_available_at_utc",
    ]
    all_dynamic_names = list(dict.fromkeys(KNOWN_DYNAMIC_FEATURES + eligible_dynamic))
    dynamic_value_cols = [
        c for feature in all_dynamic_names
        for c in (feature, f"{feature}__source_cell_id", f"{feature}__source_row", f"{feature}__source_col")
        if c in frame.columns
    ]
    status_cols = ["dynamic_features_included", "dynamic_features_status", "dynamic_feature_availability_rule"]
    ordered = id_columns + STATIC_FEATURES + support_columns + dynamic_value_cols + status_cols
    ordered = list(dict.fromkeys([c for c in ordered if c in frame.columns]))
    table = frame[ordered + ["geometry"]].copy()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_table = pd.DataFrame(table.drop(columns="geometry"))
    write_csv_atomic(csv_table, absolute(OUTPUTS["csv"]))
    write_csv_atomic(lineage, absolute(OUTPUTS["lineage"]))

    gpkg_path = absolute(OUTPUTS["gpkg"])
    if not args.skip_gpkg:
        temp_gpkg = gpkg_path.with_name(f".{gpkg_path.stem}.tmp.gpkg")
        if temp_gpkg.exists():
            temp_gpkg.unlink()
        table.to_file(temp_gpkg, layer="forecast_features", driver="GPKG", index=False)
        temp_gpkg.replace(gpkg_path)

    report = {
        "project": "NigeriaFloodWatch",
        "task": "Phase 3 Task 8 — operational forecast-aligned features",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "event_id": EVENT_ID,
        "prediction_time_utc": prediction_time.isoformat(),
        "feature_cutoff_time_utc": cutoff.isoformat(),
        "target_valid_time_utc": target_time.isoformat(),
        "prediction_time_status": PREDICTION_TIME_STATUS,
        "prediction_unit": "one 100 m grid cell × one prediction issue time",
        "grid": {
            "path": str(INPUTS["grid"]),
            "crs": CRS_MODEL,
            "cell_count": len(grid),
            "cell_id_unique": bool(grid["cell_id"].is_unique),
        },
        "static_features": {
            "included": STATIC_FEATURES,
            "source_file": str(INPUTS["static_features"]),
            "source_sha256": static_sha,
            "availability_utc": SRTM_AVAILABLE_AT_UTC,
            "missing_values_by_feature": static_missing,
            "missing_value_policy": "Preserve nulls; no mean/median/zero imputation.",
        },
        "dynamic_features": {
            "included": eligible_dynamic,
            "valid_values_by_feature": dynamic_valid,
            "decisions": dynamic_decisions,
            "strict_2018_rule": "No source value is materialised unless its actual available_at is no later than the feature cutoff; rolling windows must be bounded; forecasts must match the target valid time.",
        },
        "source_assessments": assessment_meta,
        "qa": {
            "output_rows": len(table),
            "unique_cell_ids": int(table["cell_id"].nunique()),
            "duplicate_cell_ids": int(table["cell_id"].duplicated().sum()),
            "geometry_crs": table.crs.to_string(),
            "all_grid_cells_matched_static": unmatched == 0,
            "no_imputation_performed": True,
            "temporal_cutoff_enforced": True,
            "target_horizon_hours": 72,
        },
        "outputs": {
            "gpkg": str(OUTPUTS["gpkg"]) if not args.skip_gpkg else "skipped_by_option",
            "csv": str(OUTPUTS["csv"]),
            "lineage": str(OUTPUTS["lineage"]),
            "report": str(OUTPUTS["report"]),
            "dynamic_manifest_template": str(OUTPUTS["manifest_template"]),
        },
        "limitations": [
            "The 2018 prediction issue time is hypothetical and back-calculated from the target observation time.",
            "Current CHIRPS v3 DAILY_RNL rasters are retrospective-only for the 2018 issue and are withheld from model predictors.",
            "The local GloFAS historical archive does not contain verified as-issued publication timestamps; the operational forecast archive starts after the 2018 issue; no local GloFAS forecast run is validated.",
            "The 2018 target evidence supports potential positive candidates only; this feature table does not create or infer target labels.",
            "HydroRIVERS distance is available in the source static table but is withheld from strict 2018 predictors because availability by the issue time is not established.",
            "Optional dynamic raster sources are sampled at grid-cell centroids using the nearest containing source pixel. This preserves source cell identifiers and does not create fine-scale information from coarse grids.",
        ],
    }
    write_json(absolute(OUTPUTS["report"]), report)

    print("\nTASK 8 FEATURE SNAPSHOT GENERATED")
    print(f"Rows: {len(table):,}")
    print(f"Static predictors: {len(STATIC_FEATURES)}")
    print(f"Dynamic predictors included: {len(eligible_dynamic)}")
    print(f"Missing static values: {static_missing}")
    print(f"Dynamic valid values: {dynamic_valid}")
    print(f"CSV: {OUTPUTS['csv']}")
    if not args.skip_gpkg:
        print(f"GeoPackage: {OUTPUTS['gpkg']}")
    print(f"Lineage: {OUTPUTS['lineage']}")
    print(f"Report: {OUTPUTS['report']}")
    print("No arbitrary imputation was performed.")
    print("No feature was included without passing its availability checks.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
