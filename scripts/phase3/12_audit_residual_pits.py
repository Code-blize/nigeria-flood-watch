#!/usr/bin/env python3
"""
Map and classify the residual D8 pit cells after PyFlwDir depression
conditioning with max_depth=20 m.

This diagnostic does not write a conditioned DEM or final hydrology rasters.
It reports whether residual pits lie inside the candidate prediction grid,
near the DEM edge, or outside the modelled grid.

PyFlwDir semantics:
- D8 pit codes are 0 and 255.
- D8 NoData code is 247.
- Depressions with pour-point depth >= max_depth are retained as pits.
- outlets='edge' seeds valid DEM edge cells as outlets.

Run from repository root:
    python scripts/phase3/12_audit_residual_pits.py
"""

from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from pyflwdir import dem
import geopandas as gpd

DEM_PATH = Path("data/raw/srtm/lokoja_srtm_elevation_30m_utm32n.tif")
GRID_PATH = Path("data/processed/ml/candidate_grids/grid_100m.gpkg")
OUTPUT_DIR = Path("data/processed/ml")
PITS_CSV = OUTPUT_DIR / "dem_20m_residual_pit_cells.csv"
SUMMARY_JSON = OUTPUT_DIR / "dem_20m_residual_pit_audit.json"

MAX_DEPTH_M = 20.0
CONNECTIVITY = 8
OUTLETS = "edge"
NODATA_FALLBACK = -9999.0


def main() -> None:
    for path in (DEM_PATH, GRID_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required input not found: {path}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Reading DEM and prediction grid...")
    with rasterio.open(DEM_PATH) as src:
        elevation = src.read(1).astype(np.float32, copy=False)
        transform = src.transform
        crs = src.crs
        nodata = src.nodata if src.nodata is not None else NODATA_FALLBACK
        height, width = elevation.shape
        bounds = tuple(float(v) for v in src.bounds)

    if crs is None or crs.to_epsg() != 32632:
        raise ValueError(f"Expected DEM CRS EPSG:32632, found {crs}.")
    if not np.isclose(abs(transform.a), 30.0, atol=1e-6):
        raise ValueError("Expected 30 m DEM pixel width.")
    if not np.isclose(abs(transform.e), 30.0, atol=1e-6):
        raise ValueError("Expected 30 m DEM pixel height.")

    valid = np.isfinite(elevation) & (
        elevation != np.float32(nodata)
    )
    grid = gpd.read_file(GRID_PATH)
    if grid.empty:
        raise ValueError("Prediction grid is empty.")
    if "cell_id" not in grid.columns or grid["cell_id"].duplicated().any():
        raise ValueError("Grid cell_id must exist and be unique.")
    grid = grid.to_crs(crs)

    print("Rasterizing grid footprints to DEM grid...")
    grid_mask = rasterize(
        ((geom, 1) for geom in grid.geometry if geom is not None),
        out_shape=(height, width),
        transform=transform,
        fill=0,
        dtype="uint8",
        all_touched=False,
    ).astype(bool)

    print(
        f"Running PyFlwDir conditioning: max_depth={MAX_DEPTH_M} m, "
        f"connectivity={CONNECTIVITY}, outlets='{OUTLETS}'..."
    )
    filled, d8 = dem.fill_depressions(
        elevtn=elevation,
        outlets=OUTLETS,
        nodata=float(nodata),
        max_depth=MAX_DEPTH_M,
        connectivity=CONNECTIVITY,
    )

    if d8.shape != elevation.shape:
        raise RuntimeError("Unexpected flow-direction raster shape.")

    # D8 convention: 0 and 255 denote pits; 247 denotes NoData.
    pit_mask = valid & np.isin(d8, np.array([0, 255], dtype=np.uint8))
    pit_rows, pit_cols = np.where(pit_mask)

    xs = transform.c + (pit_cols + 0.5) * transform.a
    ys = transform.f + (pit_rows + 0.5) * transform.e
    elevations = elevation[pit_rows, pit_cols]
    pit_codes = d8[pit_rows, pit_cols].astype(np.uint8)

    edge_mask = (
        (pit_rows == 0)
        | (pit_rows == height - 1)
        | (pit_cols == 0)
        | (pit_cols == width - 1)
    )

    # Distance from a pixel centre to the nearest outer raster boundary.
    dist_left = (pit_cols + 0.5) * abs(transform.a)
    dist_right = (width - pit_cols - 0.5) * abs(transform.a)
    dist_top = (pit_rows + 0.5) * abs(transform.e)
    dist_bottom = (height - pit_rows - 0.5) * abs(transform.e)
    dist_to_dem_edge = np.minimum.reduce(
        [dist_left, dist_right, dist_top, dist_bottom]
    )

    pit_in_grid = grid_mask[pit_rows, pit_cols]

    pit_table = pd.DataFrame({
        "row": pit_rows.astype(int),
        "col": pit_cols.astype(int),
        "x_utm32n_m": xs,
        "y_utm32n_m": ys,
        "elevation_m": elevations,
        "d8_code": pit_codes,
        "on_outer_dem_edge": edge_mask,
        "distance_to_dem_edge_m": dist_to_dem_edge,
        "inside_prediction_grid_rasterized": pit_in_grid,
    })
    pit_table.to_csv(PITS_CSV, index=False)

    changed_depth = (
        filled[valid].astype(np.float64)
        - elevation[valid].astype(np.float64)
    )
    changed_depth[np.abs(changed_depth) < 0.01] = 0.0
    positive = changed_depth[changed_depth > 0.0]

    no_data_codes = int((d8 == 247).sum())
    flow_codes, flow_counts = np.unique(d8[valid], return_counts=True)
    code_counts = {
        str(int(code)): int(count)
        for code, count in zip(flow_codes, flow_counts)
    }

    summary = {
        "purpose": (
            "Diagnostic classification of residual D8 pit cells under "
            "the provisional 20 m pour-point depth scenario."
        ),
        "dem": str(DEM_PATH),
        "grid": str(GRID_PATH),
        "crs": crs.to_string(),
        "dem_bounds": bounds,
        "dem_shape_rows_cols": [height, width],
        "max_depth_m": MAX_DEPTH_M,
        "max_depth_semantics": (
            "Depressions with pour-point depth greater than or equal to "
            "this threshold are retained as pits."
        ),
        "connectivity": CONNECTIVITY,
        "outlets": OUTLETS,
        "valid_dem_cells": int(valid.sum()),
        "rasterized_grid_pixels": int(grid_mask.sum()),
        "residual_pit_cells": int(len(pit_table)),
        "pit_cells_inside_prediction_grid": int(pit_in_grid.sum()),
        "pit_cells_outside_prediction_grid": int((~pit_in_grid).sum()),
        "pit_cells_on_outer_dem_edge": int(edge_mask.sum()),
        "pit_cells_within_1000m_of_dem_edge": int(
            (dist_to_dem_edge <= 1000).sum()
        ),
        "pit_cells_within_5000m_of_dem_edge": int(
            (dist_to_dem_edge <= 5000).sum()
        ),
        "pit_cells_inside_grid_and_within_1000m_of_dem_edge": int(
            (pit_in_grid & (dist_to_dem_edge <= 1000)).sum()
        ),
        "residual_pit_elevation_min_m": (
            float(elevations.min()) if len(elevations) else None
        ),
        "residual_pit_elevation_max_m": (
            float(elevations.max()) if len(elevations) else None
        ),
        "cells_modified_by_conditioning_at_least_1cm": int(positive.size),
        "max_cell_fill_adjustment_m": (
            float(positive.max()) if positive.size else 0.0
        ),
        "d8_code_counts_within_valid_dem": code_counts,
        "d8_nodata_code_247_count": no_data_codes,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "outputs": {
            "pit_cells_csv": str(PITS_CSV),
        },
        "limitations": [
            "Pits remaining after the max_depth threshold are not automatically "
            "classified as errors or genuine closed depressions.",
            "The outer DEM edge is treated as an outlet boundary by the selected "
            "PyFlwDir configuration.",
            "A 5 km buffer may truncate upstream contributing areas.",
            "This is a diagnostic only; no final flow accumulation or HAND "
            "features are generated."
        ],
    }
    SUMMARY_JSON.write_text(json.dumps(summary, indent=2))

    print("\n=== RESIDUAL PIT AUDIT ===")
    print("Residual pit cells:", len(pit_table))
    print("Inside prediction grid:", int(pit_in_grid.sum()))
    print("Outside prediction grid:", int((~pit_in_grid).sum()))
    print("On outer DEM edge:", int(edge_mask.sum()))
    print("Within 1 km of DEM edge:", int((dist_to_dem_edge <= 1000).sum()))
    print("Within 5 km of DEM edge:", int((dist_to_dem_edge <= 5000).sum()))
    print(
        "Inside grid and within 1 km of DEM edge:",
        int((pit_in_grid & (dist_to_dem_edge <= 1000)).sum())
    )
    print("D8 code counts:", code_counts)
    print("\nSaved:", PITS_CSV)
    print("Saved:", SUMMARY_JSON)
    print(
        "\nNo flow-accumulation or HAND raster has been produced by this audit."
    )


if __name__ == "__main__":
    main()
