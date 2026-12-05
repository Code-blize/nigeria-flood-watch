#!/usr/bin/env python3
"""
Build the first-version static feature table for the Lokoja 100 m grid.

Included:
- elevation_mean_m and elevation_min_m
- slope_mean_deg
- aspect_sin_mean and aspect_cos_mean
- aspect_circular_mean_deg and aspect_resultant_length
- distance_to_hydrorivers_channel_m

Aspect is aggregated with circular statistics. The 30 m source pixel is
assigned to the 100 m cell containing its centre (all_touched=False).

HAND and flow accumulation are deliberately deferred: the available DEM
extends only 5 km beyond the grid, and edge-outlet flow routing may truncate
upstream contributing areas. Drainage proximity is not separately produced
because it would duplicate the HydroRIVERS distance feature or depend on
the deferred terrain-derived drainage network.

Run from repository root:
    python scripts/phase3/13_build_static_grid_feature_dataset.py
"""

from datetime import datetime, timezone
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize

GRID_PATH = Path("data/processed/ml/candidate_grids/grid_100m.gpkg")
ELEVATION_PATH = Path("data/raw/srtm/lokoja_srtm_elevation_30m_utm32n.tif")
SLOPE_PATH = Path("data/processed/ml/features/static/slope_horn_30m.tif")
ASPECT_PATH = Path("data/processed/ml/features/static/aspect_horn_30m.tif")
RIVER_DISTANCE_PATH = Path(
    "data/processed/ml/features/static/distance_to_hydrorivers_channel_m.csv"
)
RIVER_METADATA_PATH = Path(
    "data/processed/ml/features/static/distance_to_hydrorivers_channel_metadata.json"
)

OUTPUT_DIR = Path("data/processed/ml/features/static")
OUTPUT_TABLE = OUTPUT_DIR / "static_grid_features.csv"
FEATURE_DICTIONARY = Path("data/processed/ml/feature_dictionary.csv")
COVERAGE_REPORT = OUTPUT_DIR / "static_feature_coverage_report.json"
METHODOLOGY_REPORT = Path("docs/STATIC_FEATURES_METHODOLOGY.md")

CRS = "EPSG:32632"
EXPECTED_GRID_CELLS = 320626
PIXEL_SIZE_M = 30.0
ASPECT_RESULTANT_EPSILON = 1e-8


def read_and_check_raster(path, reference=None):
    if not path.exists():
        raise FileNotFoundError(f"Required raster not found: {path}")
    with rasterio.open(path) as src:
        if src.count != 1:
            raise ValueError(f"{path}: expected one band, found {src.count}")
        if src.crs is None or src.crs.to_string() != CRS:
            raise ValueError(f"{path}: expected {CRS}, found {src.crs}")
        if not np.isclose(abs(src.transform.a), PIXEL_SIZE_M, atol=1e-6):
            raise ValueError(f"{path}: unexpected x resolution")
        if not np.isclose(abs(src.transform.e), PIXEL_SIZE_M, atol=1e-6):
            raise ValueError(f"{path}: unexpected y resolution")
        if not np.isclose(src.transform.b, 0.0) or not np.isclose(
            src.transform.d, 0.0
        ):
            raise ValueError(f"{path}: rotated raster is not supported")

        profile = {
            "width": src.width,
            "height": src.height,
            "crs": src.crs.to_string(),
            "transform": src.transform,
            "nodata": src.nodata,
            "bounds": tuple(float(v) for v in src.bounds),
            "description": src.descriptions[0],
        }

    if reference is not None:
        for key in ("width", "height", "crs", "transform"):
            if profile[key] != reference[key]:
                raise ValueError(f"Raster grid mismatch: {path} ({key})")
    return profile


def read_values(path):
    with rasterio.open(path) as src:
        return src.read(1).astype(np.float32, copy=False), src.nodata


def aggregate_mean_min(data, nodata, cell_index, n_cells):
    valid = np.isfinite(data) & (cell_index >= 0)
    if nodata is not None:
        valid &= data != np.float32(nodata)

    ids = cell_index[valid].astype(np.int64, copy=False)
    values = data[valid].astype(np.float64, copy=False)
    counts = np.bincount(ids, minlength=n_cells)
    sums = np.bincount(ids, weights=values, minlength=n_cells)

    means = np.full(n_cells, np.nan, dtype=np.float64)
    has_values = counts > 0
    means[has_values] = sums[has_values] / counts[has_values]

    minima = np.full(n_cells, np.nan, dtype=np.float64)
    if ids.size:
        minima_work = np.full(n_cells, np.inf, dtype=np.float64)
        np.minimum.at(minima_work, ids, values)
        minima[has_values] = minima_work[has_values]
    return means, minima, counts


def aggregate_mean(data, nodata, cell_index, n_cells):
    valid = np.isfinite(data) & (cell_index >= 0)
    if nodata is not None:
        valid &= data != np.float32(nodata)
    ids = cell_index[valid].astype(np.int64, copy=False)
    values = data[valid].astype(np.float64, copy=False)
    counts = np.bincount(ids, minlength=n_cells)
    sums = np.bincount(ids, weights=values, minlength=n_cells)
    means = np.full(n_cells, np.nan, dtype=np.float64)
    has_values = counts > 0
    means[has_values] = sums[has_values] / counts[has_values]
    return means, counts


def coverage_record(series, total):
    valid = int(series.notna().sum())
    return {
        "valid_cells": valid,
        "missing_cells": int(total - valid),
        "coverage_pct": float(valid / total * 100.0),
    }


def main():
    for path in (
        GRID_PATH, ELEVATION_PATH, SLOPE_PATH, ASPECT_PATH,
        RIVER_DISTANCE_PATH, RIVER_METADATA_PATH
    ):
        if not path.exists():
            raise FileNotFoundError(f"Required input missing: {path}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    FEATURE_DICTIONARY.parent.mkdir(parents=True, exist_ok=True)
    METHODOLOGY_REPORT.parent.mkdir(parents=True, exist_ok=True)

    print("Reading prediction grid...")
    grid = gpd.read_file(GRID_PATH)
    if len(grid) != EXPECTED_GRID_CELLS:
        raise ValueError(
            f"Expected {EXPECTED_GRID_CELLS:,} cells, found {len(grid):,}"
        )
    if "cell_id" not in grid:
        raise ValueError("Grid is missing cell_id.")
    if grid["cell_id"].isna().any() or grid["cell_id"].duplicated().any():
        raise ValueError("Grid cell_id values must be unique and non-null.")
    if grid.geometry.isna().any() or grid.geometry.is_empty.any():
        raise ValueError("Grid contains empty geometry.")
    if (~grid.geometry.is_valid).any():
        raise ValueError("Grid contains invalid geometry.")
    grid = grid.to_crs(CRS)
    n_cells = len(grid)

    print("Checking raster alignment...")
    elevation_profile = read_and_check_raster(ELEVATION_PATH)
    read_and_check_raster(SLOPE_PATH, elevation_profile)
    read_and_check_raster(ASPECT_PATH, elevation_profile)

    shape = (elevation_profile["height"], elevation_profile["width"])
    print("Rasterizing grid cell IDs onto the 30 m raster...")
    cell_shapes = (
        (geom, int(index)) for index, geom in enumerate(grid.geometry)
    )
    cell_index = rasterize(
        cell_shapes,
        out_shape=shape,
        transform=elevation_profile["transform"],
        fill=-1,
        dtype="int32",
        all_touched=False,
    )
    assigned_pixels = int((cell_index >= 0).sum())
    print("Assigned 30 m pixel centres:", f"{assigned_pixels:,}")

    print("Aggregating elevation mean and minimum...")
    elev_data, elev_nodata = read_values(ELEVATION_PATH)
    elevation_mean, elevation_min, elevation_count = aggregate_mean_min(
        elev_data, elev_nodata, cell_index, n_cells
    )
    del elev_data

    print("Aggregating slope mean...")
    slope_data, slope_nodata = read_values(SLOPE_PATH)
    slope_mean, slope_count = aggregate_mean(
        slope_data, slope_nodata, cell_index, n_cells
    )
    del slope_data

    print("Aggregating aspect with sine/cosine circular statistics...")
    aspect_data, aspect_nodata = read_values(ASPECT_PATH)
    aspect_valid = np.isfinite(aspect_data) & (cell_index >= 0)
    if aspect_nodata is not None:
        aspect_valid &= aspect_data != np.float32(aspect_nodata)

    aspect_ids = cell_index[aspect_valid].astype(np.int64, copy=False)
    aspect_rad = np.deg2rad(
        aspect_data[aspect_valid].astype(np.float64, copy=False)
    )
    sin_sum = np.bincount(
        aspect_ids, weights=np.sin(aspect_rad), minlength=n_cells
    )
    cos_sum = np.bincount(
        aspect_ids, weights=np.cos(aspect_rad), minlength=n_cells
    )
    aspect_count = np.bincount(aspect_ids, minlength=n_cells)

    aspect_sin_mean = np.full(n_cells, np.nan)
    aspect_cos_mean = np.full(n_cells, np.nan)
    aspect_resultant = np.full(n_cells, np.nan)
    aspect_circular_mean = np.full(n_cells, np.nan)

    has_aspect = aspect_count > 0
    aspect_sin_mean[has_aspect] = (
        sin_sum[has_aspect] / aspect_count[has_aspect]
    )
    aspect_cos_mean[has_aspect] = (
        cos_sum[has_aspect] / aspect_count[has_aspect]
    )
    aspect_resultant[has_aspect] = np.hypot(
        aspect_sin_mean[has_aspect], aspect_cos_mean[has_aspect]
    )

    stable = has_aspect & (aspect_resultant > ASPECT_RESULTANT_EPSILON)
    aspect_circular_mean[stable] = (
        np.degrees(
            np.arctan2(
                aspect_sin_mean[stable], aspect_cos_mean[stable]
            )
        ) + 360.0
    ) % 360.0
    del aspect_data, aspect_rad, aspect_ids, sin_sum, cos_sum

    print("Joining the validated HydroRIVERS distance table...")
    river_distance = pd.read_csv(RIVER_DISTANCE_PATH)
    required = {"cell_id", "distance_to_hydrorivers_channel_m"}
    if not required.issubset(river_distance.columns):
        raise ValueError("River-distance file is missing required columns.")
    if river_distance["cell_id"].isna().any():
        raise ValueError("River-distance table contains null cell IDs.")
    if river_distance["cell_id"].duplicated().any():
        raise ValueError("River-distance table contains duplicate cell IDs.")
    if set(river_distance["cell_id"]) != set(grid["cell_id"]):
        raise ValueError("River-distance cell IDs do not match the grid.")

    output = pd.DataFrame({
        "cell_id": grid["cell_id"].to_numpy(),
        "elevation_mean_m": elevation_mean,
        "elevation_min_m": elevation_min,
        "slope_mean_deg": slope_mean,
        "aspect_sin_mean": aspect_sin_mean,
        "aspect_cos_mean": aspect_cos_mean,
        "aspect_circular_mean_deg": aspect_circular_mean,
        "aspect_resultant_length": aspect_resultant,
        "elevation_sample_count": elevation_count.astype(np.int32),
        "slope_sample_count": slope_count.astype(np.int32),
        "aspect_sample_count": aspect_count.astype(np.int32),
    })
    output = output.merge(
        river_distance[["cell_id", "distance_to_hydrorivers_channel_m"]],
        on="cell_id",
        how="left",
        validate="one_to_one",
        sort=False,
    )

    if len(output) != n_cells or output["cell_id"].duplicated().any():
        raise RuntimeError("Output does not contain one row per grid cell.")
    if not output["cell_id"].equals(grid["cell_id"].reset_index(drop=True)):
        raise RuntimeError("Output grid order/IDs differ from input grid.")

    for col in (
        "elevation_mean_m", "elevation_min_m",
        "slope_mean_deg", "distance_to_hydrorivers_channel_m"
    ):
        if output[col].isna().any():
            raise RuntimeError(
                f"Essential feature {col} has missing values; stopping."
            )

    if output["slope_mean_deg"].lt(0).any() or output["slope_mean_deg"].gt(90).any():
        raise RuntimeError("Slope values fall outside [0, 90].")
    if output["distance_to_hydrorivers_channel_m"].lt(0).any():
        raise RuntimeError("Negative river distance found.")
    if output["aspect_resultant_length"].dropna().gt(1.000001).any():
        raise RuntimeError("Aspect resultant length exceeds 1.")

    output.to_csv(OUTPUT_TABLE, index=False)

    river_meta = json.loads(RIVER_METADATA_PATH.read_text())

    specs = [
        ("elevation_mean_m",
         "Mean SRTM elevation of 30 m pixel centres assigned to the 100 m cell.",
         "m", "USGS/SRTMGL1_003 (SRTM V3 / SRTM Plus)",
         "NASA / USGS / JPL-Caltech; exported via Google Earth Engine",
         str(ELEVATION_PATH), "1 arc-second (~30 m); exported at 30 m",
         "Pixel-centre assignment; arithmetic mean",
         "No valid assigned DEM pixels -> null",
         "Static terrain predictor", "Vertical reference follows SRTM product metadata (EGM96)."),
        ("elevation_min_m",
         "Minimum SRTM elevation among 30 m pixel centres assigned to the 100 m cell.",
         "m", "USGS/SRTMGL1_003 (SRTM V3 / SRTM Plus)",
         "NASA / USGS / JPL-Caltech; exported via Google Earth Engine",
         str(ELEVATION_PATH), "1 arc-second (~30 m); exported at 30 m",
         "Pixel-centre assignment; minimum of valid pixels",
         "No valid assigned DEM pixels -> null",
         "Static terrain predictor / sensitivity alternative",
         "Retained alongside mean; not assumed to be the sole representative elevation."),
        ("slope_mean_deg",
         "Mean Horn 3x3 slope of valid 30 m pixel centres assigned to the 100 m cell.",
         "degrees", "Derived from USGS/SRTMGL1_003 elevation",
         "Derived locally with NumPy and rasterio", str(SLOPE_PATH), "30 m",
         "Horn 3x3; pixel-centre assignment; arithmetic mean",
         "No valid assigned slope pixels -> null; outer one-pixel derivative border is NoData",
         "Static terrain predictor",
         "Prediction grid lies inside the derivative one-pixel-inset extent."),
        ("aspect_sin_mean",
         "Mean sine of valid aspect directions within the 100 m cell.",
         "dimensionless", "Derived from USGS/SRTMGL1_003 elevation",
         "Derived locally using Horn 3x3 and circular statistics",
         str(ASPECT_PATH), "30 m",
         "Arithmetic mean of sine of aspect angles",
         "No valid non-flat aspect pixels -> null",
         "Circular aspect predictor",
         "Use together with aspect_cos_mean."),
        ("aspect_cos_mean",
         "Mean cosine of valid aspect directions within the 100 m cell.",
         "dimensionless", "Derived from USGS/SRTMGL1_003 elevation",
         "Derived locally using Horn 3x3 and circular statistics",
         str(ASPECT_PATH), "30 m",
         "Arithmetic mean of cosine of aspect angles",
         "No valid non-flat aspect pixels -> null",
         "Circular aspect predictor",
         "Use together with aspect_sin_mean; flat terrain aspect is undefined."),
        ("aspect_circular_mean_deg",
         "Circular mean aspect direction reconstructed from the mean sine and cosine.",
         "degrees clockwise from north", "Derived from USGS/SRTMGL1_003 elevation",
         "Derived locally using circular statistics", str(ASPECT_PATH), "30 m",
         "atan2(mean sine, mean cosine), mapped to [0, 360)",
         "No valid non-flat pixels or near-zero resultant vector -> null",
         "Descriptive aspect summary",
         "Not an arithmetic mean of degrees."),
        ("aspect_resultant_length",
         "Magnitude of the mean aspect unit vector, indicating within-cell directional coherence.",
         "dimensionless (0 to 1)", "Derived from USGS/SRTMGL1_003 elevation",
         "Derived locally using circular statistics", str(ASPECT_PATH), "30 m",
         "sqrt(aspect_sin_mean^2 + aspect_cos_mean^2)",
         "No valid non-flat aspect pixels -> null",
         "Aspect coherence descriptor",
         "Values near zero indicate mixed or weakly coherent aspect directions."),
        ("distance_to_hydrorivers_channel_m",
         "Distance from the 100 m cell centroid to the nearest mapped line in the selected local HydroRIVERS network.",
         "m", "HydroRIVERS v1.0 Africa", "HydroSHEDS / WWF",
         "data/processed/ml/features/static/lokoja_hydrorivers_5km_buffer_candidate.gpkg",
         "15 arc-seconds (~500 m)", "Nearest line distance in EPSG:32632; local network intersects exact 5 km grid buffer",
         "No nearest reach -> null; all cells matched in current extracted candidate network",
         "Static channel-proximity predictor",
         "Not a complete inventory of minor local waterways."),
    ]

    dictionary_rows = []
    coverage = {}
    for (name, definition, unit, dataset, provider, source_path, resolution,
         method, missing_rule, role, notes) in specs:
        record = coverage_record(output[name], n_cells)
        coverage[name] = record
        dictionary_rows.append({
            "feature_name": name,
            "definition": definition,
            "unit": unit,
            "source_dataset": dataset,
            "provider": provider,
            "source_path": source_path,
            "native_spatial_resolution": resolution,
            "processing_crs": CRS,
            "method": method,
            "valid_cells": record["valid_cells"],
            "missing_cells": record["missing_cells"],
            "coverage_pct": round(record["coverage_pct"], 6),
            "missing_data_rule": missing_rule,
            "role": role,
            "notes": notes,
        })

    pd.DataFrame(dictionary_rows).to_csv(
        FEATURE_DICTIONARY, index=False
    )

    support_coverage = {
        "elevation_sample_count": coverage_record(
            output["elevation_sample_count"].where(
                output["elevation_sample_count"] > 0
            ), n_cells
        ),
        "slope_sample_count": coverage_record(
            output["slope_sample_count"].where(
                output["slope_sample_count"] > 0
            ), n_cells
        ),
        "aspect_sample_count": coverage_record(
            output["aspect_sample_count"].where(
                output["aspect_sample_count"] > 0
            ), n_cells
        ),
    }

    report = {
        "status": "PASS",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "grid": str(GRID_PATH),
        "grid_crs": CRS,
        "grid_cell_count": n_cells,
        "source_raster_grid": {
            "width": elevation_profile["width"],
            "height": elevation_profile["height"],
            "crs": elevation_profile["crs"],
            "resolution_m": [PIXEL_SIZE_M, PIXEL_SIZE_M],
            "bounds": elevation_profile["bounds"],
        },
        "aggregation_method": (
            "Rasterize grid IDs to 30 m raster with pixel-centre assignment "
            "(all_touched=False); aggregate by grid ID."
        ),
        "assigned_30m_pixel_centres": assigned_pixels,
        "feature_coverage": coverage,
        "support_sample_coverage": support_coverage,
        "river_distance_source_metadata": river_meta,
        "qa": {
            "output_rows": int(len(output)),
            "unique_cell_ids": int(output["cell_id"].nunique()),
            "duplicate_cell_ids": int(output["cell_id"].duplicated().sum()),
            "missing_elevation_mean": int(output["elevation_mean_m"].isna().sum()),
            "missing_elevation_min": int(output["elevation_min_m"].isna().sum()),
            "missing_slope_mean": int(output["slope_mean_deg"].isna().sum()),
            "missing_aspect_circular_mean": int(
                output["aspect_circular_mean_deg"].isna().sum()
            ),
            "missing_river_distance": int(
                output["distance_to_hydrorivers_channel_m"].isna().sum()
            ),
            "slope_min_deg": float(output["slope_mean_deg"].min()),
            "slope_max_deg": float(output["slope_mean_deg"].max()),
            "river_distance_min_m": float(
                output["distance_to_hydrorivers_channel_m"].min()
            ),
            "river_distance_max_m": float(
                output["distance_to_hydrorivers_channel_m"].max()
            ),
        },
        "deferred_or_excluded_candidates": [
            {
                "feature": "relative_elevation_m / HAND",
                "status": "deferred",
                "reason": (
                    "HAND requires a defensible conditioned DEM, drainage mask "
                    "and flow paths. The 5 km DEM buffer and edge-outlet "
                    "routing have not been shown to preserve complete upstream "
                    "connectivity."
                ),
            },
            {
                "feature": "flow_accumulation",
                "status": "deferred",
                "reason": (
                    "The 5 km DEM buffer may truncate upstream contributing "
                    "areas under edge-outlet routing."
                ),
            },
            {
                "feature": "drainage_proximity",
                "status": "not separately produced",
                "reason": (
                    "Would duplicate HydroRIVERS channel distance or depend "
                    "on the deferred terrain-derived drainage network."
                ),
            },
        ],
        "outputs": {
            "static_grid_features": str(OUTPUT_TABLE),
            "feature_dictionary": str(FEATURE_DICTIONARY),
            "coverage_report": str(COVERAGE_REPORT),
            "methodology_document": str(METHODOLOGY_REPORT),
        },
    }
    COVERAGE_REPORT.write_text(json.dumps(report, indent=2))

    methodology = f"""# Static Feature Dataset — Lokoja Pilot

**Status:** First-version static feature dataset generated  
**Created (UTC):** {report['created_at_utc']}  
**Prediction unit:** 100 m grid cell  
**Grid cells:** {n_cells:,}  
**Processing CRS:** EPSG:32632

## Scope decision

The first-version static feature table includes elevation, slope, circularly encoded aspect and distance to the selected HydroRIVERS channel network.

HAND (relative elevation) and flow accumulation are deferred. The available DEM extends 5 km beyond the prediction grid. Edge-outlet routing treats valid DEM boundary cells as outlets, and the current extent has not been demonstrated to contain complete upstream contributing areas. Producing these features now could create misleading values. A separate drainage-proximity feature is not produced because it would duplicate channel distance or depend on the deferred terrain-derived drainage network.

## Input sources

| Input | Source | Native / working resolution |
|---|---|---|
| Elevation | NASA/USGS SRTM V3 / SRTM Plus; Earth Engine collection USGS/SRTMGL1_003 | 1 arc-second (~30 m); exported at 30 m |
| Slope | Horn 3x3 derivative from the projected elevation raster | 30 m |
| Aspect | Horn 3x3 derivative from the same elevation raster | 30 m |
| River network | HydroRIVERS v1.0 Africa, subset intersecting exact 5 km grid buffer | 15 arc-seconds (~500 m) |

The legacy three-band elevation/slope/aspect raster is not used for modelling because its derivative settings were undocumented. Slope and aspect were recomputed consistently from the wider elevation raster.

## Aggregation to 100 m grid

Grid polygons were rasterized onto the 30 m raster using pixel-centre assignment (all_touched=False). Each 30 m source pixel is assigned to the grid cell containing its centre. This is a pixel-centre sampling method, not fractional-area zonal statistics.

- Elevation: mean and minimum of valid assigned pixels.
- Slope: arithmetic mean of valid assigned pixels.
- Aspect: mean sine and cosine of directions; circular mean and resultant length are also reported. Flat pixels have undefined aspect and are excluded.
- River distance: previously validated centroid-to-nearest-channel distance joined by cell_id.

## Included features

| Feature | Unit | Method |
|---|---|---|
| elevation_mean_m | m | Mean SRTM elevation in each cell |
| elevation_min_m | m | Minimum SRTM elevation in each cell |
| slope_mean_deg | degrees | Mean Horn 3x3 slope |
| aspect_sin_mean | dimensionless | Mean sine of aspect |
| aspect_cos_mean | dimensionless | Mean cosine of aspect |
| aspect_circular_mean_deg | degrees clockwise from north | Circular mean from sine/cosine |
| aspect_resultant_length | 0–1 | Magnitude of mean aspect vector |
| distance_to_hydrorivers_channel_m | m | Centroid-to-nearest selected HydroRIVERS line |

Sample-count fields (elevation_sample_count, slope_sample_count, aspect_sample_count) are QA/support fields, not primary predictors.

## Coverage and missing data

Exact coverage counts are in {COVERAGE_REPORT}. The build requires one row per grid cell, unique cell IDs, complete elevation/slope/river-distance values, nonnegative river distance, and slope in [0, 90] degrees. Aspect may be missing where all assigned terrain samples have undefined aspect (flat terrain) or no stable circular resultant. Missing aspect is not replaced with zero.

## HydroRIVERS limitations

HydroRIVERS is a regional-scale mapped river network, not a complete local inventory of all minor waterways. The feature measures distance to the nearest mapped HydroRIVERS reach in the selected local candidate network, not distance to every real-world waterway or water edge. Copernicus overlap provides spatial consistency evidence, not proof of complete channel coverage or centreline positional accuracy.

## Deferred features

| Feature | Status | Reason |
|---|---|---|
| relative_elevation_m / HAND | Deferred | Requires defensible drainage mask and complete flow paths |
| flow_accumulation | Deferred | Current DEM buffer may truncate upstream contributing areas |
| drainage_proximity | Not separately produced | Redundant with channel distance or dependent on deferred drainage network |

These are explicit scope decisions, not zero-valued features.

## Reproducibility

Processing script: scripts/phase3/13_build_static_grid_feature_dataset.py

Outputs:
- {OUTPUT_TABLE}
- {FEATURE_DICTIONARY}
- {COVERAGE_REPORT}
- {METHODOLOGY_REPORT}
"""
    METHODOLOGY_REPORT.write_text(methodology)

    print("\\n=== STATIC FEATURE DATASET CREATED ===")
    print("Table:", OUTPUT_TABLE)
    print("Rows:", len(output))
    print("Feature dictionary:", FEATURE_DICTIONARY)
    print("Coverage report:", COVERAGE_REPORT)
    print("Methodology:", METHODOLOGY_REPORT)

    print("\\n=== FEATURE COVERAGE ===")
    for name, values in coverage.items():
        print(
            f"{name}: {values['valid_cells']:,}/{n_cells:,} "
            f"({values['coverage_pct']:.3f}%)"
        )

    print("\\n=== SAMPLE SUPPORT ===")
    for name, values in support_coverage.items():
        print(
            f"{name}: {values['valid_cells']:,}/{n_cells:,} "
            f"({values['coverage_pct']:.3f}%)"
        )

    print("\\n=== FINAL QA ===")
    print("Rows:", len(output))
    print("Unique cell IDs:", output["cell_id"].nunique())
    print("Duplicate IDs:", output["cell_id"].duplicated().sum())
    print("Missing elevation mean:", output["elevation_mean_m"].isna().sum())
    print("Missing slope mean:", output["slope_mean_deg"].isna().sum())
    print("Missing circular aspect:", output["aspect_circular_mean_deg"].isna().sum())
    print("Missing river distance:",
          output["distance_to_hydrorivers_channel_m"].isna().sum())
    print("Status:", report["status"])


if __name__ == "__main__":
    main()
